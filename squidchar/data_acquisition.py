"""
These data acquisition routines are based on my 
routines from squid_mux_cringe_pluginbut instead of being
a plug-in to CRINGE they take advantage of the new remote
commands that are implemented in the "advanced RPC edition"
of CRINGE (you can check which version you're using by 
looking at the title bar of the window. I am trying to make
sure that is always updated.)

I also take some inspiration from Carl's squid screening code,
especially as it relates to the structure of stored data.

These functions try to ensure the setup is correct before measuring,
but they don't do everything. If you want to make a robust
data acquisition script that does everything, call 
cc.load_configuration before a measurement to load a reference
configuration of all the cringe settings. For SUMO2a that was 
baked into the workflow (operator loaded a cringe pickle file)

These scripts ensure that the dfb cards are correct,
but don't do much if anything to configure the bad cards.
"""

from cringe import cringe_control
from pathlib import Path 
import yaml
from datetime import datetime
from squid_ssa_char.modules import daq as daqlib
import time
import numpy as np
from glob import glob
from .analysis_helpers import natural_keys, get_most_recent_data_folder
from tqdm.auto import tqdm
from git import Repo

def get_triangle_period(log2_dwell=2, log2_num_steps=10, step_size=6):
    """
    The parameters here are the same as the numbers you'd find in the spin boxes in CRINGE under
    triangle setup.

    :param log2_dwell: log2(number of clock cycles to wait per step)
    :type log2_dwell: int
    :param log2_num_steps: log2(number of steps per ramp)
    :type log2_num_steps: int
    :param step_size: Number of DAC units to step by. Unused but kept as a parameter so you can call this function with **dictionary_of_triangle_settings
    :param step_size: int

    :return: triangle wave period, in clock cycles.
    :rtype: int
    """
    return(2**log2_dwell * 2**log2_num_steps * 2)

class MuxQA:
    def __init__(self, configfile,note=""):
        with open(configfile, 'r') as yamlfile:
            self.cfg = yaml.load(yamlfile, Loader=yaml.FullLoader)
        self.cc = cringe_control.CringeControl()
        dmy = datetime.now().strftime("%d%b%y").lower()
        self.rcw = self.cfg["chip_info"]["chip_rcw"]
        if self.cfg["chip_info"]["n_chips"]==1:
            self.dut_id = f'w{self.rcw[2]:02d}_r{self.rcw[0]:02d}_c{self.rcw[1]:02d}'
            self.wafer_no = self.rcw[2]
        else:
            self.dut_id = "several"
            self.wafer_no = "undefined"

        self.dpath = Path(self.cfg["io"]["data_folder"].format(
            WAFER_NO= self.wafer_no,
            DUT_ID = self.dut_id,
            CHIP_DESIGN=self.cfg["chip_info"]["chip_design_name"],
            NOTE=note,
            DMY=dmy
        ))
        if self.dpath.is_dir():
            pass
            # TODO: figure out if we want to force the user
            # to change folders
        self.ncols = len(self.cfg["wiring"]["columns"])
        self.usedrows = np.array(self.cfg["wiring"]["rs_sequence"])>=0
        self.nrows = np.sum(self.usedrows)
        self.dpath.mkdir(parents=True, exist_ok=True)
        self.navgs = self.cfg["shared_test_params"]["num_avgs"]
        this_files_location = Path(__file__).parent.resolve()
        git = Repo(this_files_location,search_parent_directories=True)
        self.cfg["io"]["acquire_version"]=git.head.object.hexsha

    def sq1_set_tower(self,dac):
        sq1_bias_tower=self.cfg["wiring"]["sq1_bias"]
        if "sq1_bias_channels" in self.cfg["wiring"]:
            towerchans = self.cfg["wiring"]["sq1_bias_channels"]
            if type(towerchans) is str and "all" in towerchans:
                self.cc.set_tower_card_all_channels(sq1_bias_tower,dac)
            elif type(towerchans) is list:
                for channel in towerchans:
                    self.cc.set_tower_channel(sq1_bias_tower,str(channel),dac)
        else:
            self.cc.set_tower_card_all_channels(sq1_bias_tower,dac)
    
    def cringe_setup_common(self, fb_loc, echo_channel=None):
        """
        Do normal things to get cringe into a known state
        if echo_channel is None, the echo triangle will be put onto the
        same channel as fb, otherwise you can set it somewhere else
        (e.g. if you're servoing on ssafb and you want the triangle on sq1fb)
        """
        self.cc.feedback_lock_all("off")
        self.cc.enable_triangle_all("off")
        self.cc.set_send_mode(fb_loc)
        self.cc.set_channel_offset("all","all",fb_loc,8192) 
        self.cc.feedback_lock_all(fb_loc)
        echo_row = self.cfg["shared_test_params"]["row_for_triangle_echo"]
        echo_chan = echo_channel or fb_loc
        self.cc.enable_dummy_triangle_for_echo(echo_row, echo_chan)
        time.sleep(1)
        self.cc.resync()
        time.sleep(1)

    def _sq1_bias_sweep(self,data_folder):
        """
        The backbone of both sq1 bias sweep and sq1 bias sweep nulls

        """
        # turn off all feedback PID loops
        
        self.sq1_set_tower(0)
        tri_params = self.cfg["sq1_bias_ramp"]["triangle_params"]
        self.cc.set_tri_params(**tri_params)
        tri_pd = get_triangle_period(**tri_params)
        daq = daqlib.Daq(tri_period=tri_pd, averages=self.navgs)
        sq1fb_loc = self.cfg["wiring"]["sq1_fb"]
        ssafb_loc = self.cfg["wiring"]["ssa_fb"]
        self.cringe_setup_common(ssafb_loc, echo_channel=sq1fb_loc)
        self.cc.enable_triangle_all(sq1fb_loc)
        ramp_params = self.cfg["sq1_bias_ramp"]["bias_ramp"]
        bias_array = np.linspace(
            ramp_params["start_dac"], 
            ramp_params["stop_dac"], 
            ramp_params["num_steps"],
            dtype=int
        )
        for bias_idx in tqdm(range(len(bias_array))):
            self.sq1_set_tower(bias_array[bias_idx])
            time.sleep(0.5)
            fb,err = daq.take_average_data()
            np.savez_compressed(data_folder/f"bias{bias_array[bias_idx]}.npz", fb=fb)
        self.cc.save_configuration((data_folder/"cringe_config.pkl").resolve())
        self.dump_cfg_yaml(data_folder/"cfg.yaml")

    def verify_sequence_states(self, seq_path, sequence):
        max_states = []
        for state in sequence:
            try:
                max_states.append(max(state))
            except ValueError:
                pass
        n_bad_cards = max(max_states)//16 + 1
        seq_files = []
        for i in range(n_bad_cards):
            with open(str(seq_path)+str(i), 'r') as seqfile:
                seq_files.append(seqfile.readlines())
        for i, state in enumerate(sequence):
            seq_arr = np.array(state)
            for j in range(n_bad_cards):
                seq_arr_one_card = seq_arr[np.logical_and(seq_arr<16*(j+1),seq_arr>=16*j)]
                seq_arr_one_card -= 16*j 
                seq_int = np.sum(2**seq_arr_one_card)

                assert seq_int == int(seq_files[j][i]), f"for state {i} CRINGE and yaml sequences do not match"

    def verify_normal_sequence_states(self, seq_path):
        # translate the normal sequence from the yaml file into
        # one that can be understood by verify_sequence_states
        rs = self.cfg["wiring"]["rs_sequence"]
        if self.cfg["wiring"]["is_two_level"]:
            cs = self.cfg["wiring"]["cs_sequence"]
            self.verify_sequence_states(seq_path, zip(rs,cs))
        else:
            self.verify_sequence_states(seq_path, rs)
            # TODO: untested / test this. It probably won't work
            # because 1ls usually take 2 badcards to work, and I have
            # only implemented 1 badcard.

    def verify_diagnostic_sequence_states(self,seq_path):
        self.verify_sequence_states(seq_path, self.cfg["wiring"]["null_sweep"])

    def dump_cfg_yaml(self, path):
        with open(path, 'w') as yamlfile:
            yaml.dump(self.cfg, yamlfile)

    def sq1_bias_sweep(self):
        now = datetime.now()
        timestr = now.strftime("T%H-%M-%S")
        # ensure that the states match what is in the yaml file
        # call _sq1... with the correct folder name
        data_folder = self.dpath / (self.cfg["io"]["sq1_bias_folder"]+timestr)
        data_folder.mkdir(parents=True, exist_ok=True)
        self.cc.save_sequence((data_folder / "sequence_card").resolve())
        self.verify_normal_sequence_states(data_folder / "sequence_card")
        self._sq1_bias_sweep(data_folder)

    def sq1_bias_sweep_null(self):
        now = datetime.now()
        timestr = now.strftime("T%H-%M-%S")
        data_folder = self.dpath / (self.cfg["io"]["sq1_nulls_folder"]+timestr)
        data_folder.mkdir(parents=True, exist_ok=True)
        self.cc.save_sequence((data_folder / "sequence_card").resolve())
        self.verify_diagnostic_sequence_states(data_folder / "sequence_card")
        self._sq1_bias_sweep(data_folder)

    def set_ssafb_for_sq1_servo(self):
        """
        If we servo on sq1 for the input measurement, we need to 
        ensure that all of the channels can lock.
        """
        
        #first find the data. get candidate folders and select the most recent
        latest = get_most_recent_data_folder(self.dpath / self.cfg["io"]["sq1_bias_folder"])
        data_files = glob(latest+"/*.npz")
        # Now find something close to the correct bias
        bias_for_input_ramp = self.cfg["input_ramp"]["sq1_bias"]
        # This does not need to be backwards compatible thank heavens
        dfile_bias_list = []
        for d_filename in data_files:
            filepath = Path(d_filename)
            file_name_only = filepath.name
            bias_value = int(file_name_only.replace("bias","").replace(".npz",""))
            dfile_bias_list.append(bias_value)
        dfile_bias_arr = np.array(dfile_bias_list)
        best_bias_idx = np.argmin(np.abs(dfile_bias_arr - bias_for_input_ramp))
        data = np.load(data_files[best_bias_idx])["fb"]
        ssa_loc = self.cfg["wiring"]["ssa_fb"]
        for i in range(self.ncols):
            for j in range(self.nrows):
                fb = int(np.median(data[i,j]))
                self.cc.set_channel_offset(str(i),str(j),ssa_loc,fb)

    def set_input_triangle(self, state):
        """
        parses the input triangle location from the config file
        and turns the triangle on or off based on "state": True=on, False=off
        """
        if self.cfg["wiring"]["input_card_type"] == "dfb":
            if state:
                channel=self.cfg["wiring"]["input_card_channel"]
            else:
                channel="off"
            for column in self.cfg["wiring"]["input_card_locations"]:
                self.cc.enable_triangle_column(column, channel)
        elif self.cfg["wiring"]["input_card_type"] == "bad16":
            in_cards = self.cfg["wiring"]["input_card_locations"]
            for chan in self.cfg["wiring"]["input_card_channel"]:
                card_idx = in_cards[chan//16]
                card_channel = chan%16
                self.cc.set_rs_params(
                    widget_index=card_idx, 
                    row_index=card_channel,
                    dc=self.cfg["input_ramp"]["use_dc"], 
                    # THE ENTIRE
                    tri=state # AREA!
                )
        else:
            raise ValueError("invalid input_card_type")

    def input_ramp(self):
        # Bias the squids
        now = datetime.now()
        timestr = now.strftime("T%H-%M-%S")
        data_folder = self.dpath / self.cfg["io"]["input_ramp_folder"] / f"run{timestr}"
        data_folder.mkdir(parents=True, exist_ok=True)
        self.sq1_set_tower(self.cfg["input_ramp"]["sq1_bias"])

        # Configure the triangle and set up the easy client
        tri_params = self.cfg["input_ramp"]["triangle_params"]
        self.cc.set_tri_params(**tri_params)
        tri_pd = get_triangle_period(**tri_params)
        daq = daqlib.Daq(tri_period=tri_pd, averages=self.navgs)

        # Configure the servo
        servo_on = self.cfg["input_ramp"]["servo_on"]+"_fb"
        fb_loc = self.cfg["wiring"][servo_on]
        self.cringe_setup_common(fb_loc)

        # I could imagine the baseline acquisition coming
        # in handy for noise statistics.
        self.set_input_triangle(False)

        time.sleep(0.5)
        fb,err = daq.take_average_data()
        np.savez_compressed(data_folder/"baselines.npz", fb=fb)

        self.set_input_triangle(True)
        time.sleep(0.5)
        fb,err = daq.take_average_data()
        np.savez_compressed(data_folder/"data.npz", fb=fb)
        self.cc.save_configuration((data_folder/"cringe_config.pkl").resolve())
        self.dump_cfg_yaml(data_folder/"cfg.yaml")

    def fas_sweep_1d(self):
        # set up folder and bias sq1s
        now = datetime.now()
        timestr = now.strftime("T%H-%M-%S")
        data_folder = self.dpath / self.cfg["io"]["fas_1d_folder"] / f"run{timestr}"
        data_folder.mkdir(parents=True, exist_ok=True)
        self.sq1_set_tower(self.cfg["fas_ramp"]["sq1_bias"])

        # Configure the triangle and set up the easy client
        tri_params = self.cfg["fas_ramp"]["triangle_params"]
        self.cc.set_tri_params(**tri_params)
        tri_pd = get_triangle_period(**tri_params)
        daq = daqlib.Daq(tri_period=tri_pd, averages=self.navgs)

        # Servo on the ssa
        ssa_loc = self.cfg["wiring"]["ssa_fb"]
        sq1_loc = self.cfg["wiring"]["sq1_fb"]
        self.cringe_setup_common(ssa_loc, echo_channel=sq1_loc)

        # enable the triangles
        for card in self.cfg["fas_ramp"]["rs_card"]:
            self.cc.set_rs_params(card, "all", tri=1)

        time.sleep(0.5)
        fb,err = daq.take_average_data()
        np.savez_compressed(data_folder/"data.npz", fb=fb)

    def null_sweep_to_file(self,save_file_location):
        sequence = self.cfg["wiring"]["null_sweep"]
        max_states = []
        for state in sequence:
            try:
                max_states.append(max(state))
            except ValueError:
                pass
        n_bad_cards = max(max_states)//16 + 1

        for i in range(n_bad_cards):
            with open(str(save_file_location)+str(i), 'w') as seqfile:
                for j in range(64):
                    try:
                        seq_arr = np.array(sequence[j])
                        seq_arr_this_card = seq_arr[np.logical_and(seq_arr<16*(i+1),seq_arr>=16*i)]
                        seq_arr_this_card -= 16*i
                        seq_int = int(np.sum(2**seq_arr_this_card))
                    except IndexError:
                        seq_int = 0
                    seqfile.write(f"{seq_int}\n")
       