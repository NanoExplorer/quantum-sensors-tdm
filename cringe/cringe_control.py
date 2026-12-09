'''
Helper for talking to cringe remotely

G Hilton 2020-12
'''
import zmq
import time
import warnings
CRINGE_PORT = 5509



CRINGE_COMMANDS = {
    'setup_crate': {
        'fname': 'full_crate_init',
        'args': None,
        'help': 'Full crate init'
    },
    'full_tune': {
        'fname': 'extern_tune',
        'args': None,
        'help': 'Full tune'
    },
    'relock_fba': {
        'fname': 'rpc_relock_fba',
        'args': ['col', 'row'],
        'help': 'relock FBA for col and row, column matches dastard after tune'
    },
    'relock_all_locked_fba': {
        'fname': 'rpc_relock_all_locked_fba',
        'args': ['col'],
        'help': 'relock FBA for each row in col that is locked'
    },
    'relock_fbb': {
        'fname': 'rpc_relock_fbb',
        'args': ['col', 'row'],
        'help': 'relock FBB for col and row, column matches dastard after tune'
    },
    'relock_all_locked_fbb': {
        'fname': 'rpc_relock_all_locked_fbb',
        'args': ['col'],
        'help': 'relock FBB for each row in col that is locked'
    },
    'set_arl_off': {
        'fname': 'rpc_set_arl_off',
        'args': None,
        'help': 'set ARL (autorelock) off for all rows in this column'
    },
    'set_fba_offset': {
        'fname': 'rpc_set_fba_offset',
        'args': ['col', 'fba_offset'],
        'help': 'set fba_offset for all rows in this column'
    },
    'set_fb_i': {
        'fname': 'rpc_set_fb_i',
        'args': ['col', 'fb_i'],
        'help': 'set feedback parameter I for all rows in this column'
    },
    'set_tower_channel': {
        'fname':
        'rpc_set_tower_channel',
        'args': ['cardname', 'bayname', 'dacvalue'],
        'help':
        'set the dac value for a tower card by cardname and bayname (strings)'
    },
    'set_tower_card_all_channels': {
        'fname': 'rpc_set_tower_card_all_channels',
        'args': ['cardname', 'dacvalue'],
        'help': 'set the dac value for all tower channels in one card'
    },
    'set_sequence_length': {
        'fname': 'rpc_set_seq_len',
        'args': ['length'],
        'help': 'Set the number of rows to read.'
    },
    'save_configuration': {
        'fname':'rpc_save_config', 
        'args':['filename'], 
        'help':'Command cringe to save its current configuration to a pickle file.'
    },
    'save_sequence': {
        'fname':'rpc_save_sequence', 
        'args':['filename'], 
        'help':'Command cringe to save the bad16 sequences.'
    },
    'set_channel_offset': {
        'fname':'rpc_set_channel_offset', 
        'args':['col','row','a_or_b','dac'], 
        'help':'set 1 row DAC value'
    },
    #    'devtest':{'fname':'devtest', 'args':['arg1'], 'help':'temporary for development testing'},
    #    'cmd':{'fname':name, 'args':[], 'help':''},
    'resync': {
        'fname': 'rpc_resync',
        'args': None,
        'help': 'command cringe to resync the crate'
    },
    'feedback_lock_all': {
        'fname': 'rpc_feedback_lock_all',
        'args': ["channel"],
        'help': 'Turn on/off FBA/FBB for the master vector on the dfbclk. Channel can be "A","B", or "OFF"'
    },
    "set_tri_params":{
        'fname': "rpc_set_tri_params",
        'args': ["log2_dwell", "log2_num_steps", "step_size"],
        'help': "set the parameters for the triangle generator."
    },
    "set_send_mode":{
        'fname': "rpc_set_send_mode",
        'args': ["channel"],
        'help': "set the dfbclk master vector send mode to FBA/err (A), FBB/err (B), or FBA/FBB (AB). (setting to test_pattern is not implemented because it would crash dastard)"
    },
    "enable_triangle_all":{
        'fname': "rpc_enable_triangle_all",
        'args': ["channel"],
        'help': "set the dfbclk master vector triangle on/off. Channel can be 'A', 'B', or 'OFF' to turn both triangles off."
    },
    "enable_triangle_column":{
        'fname':'rpc_enable_triangle_column',
        'args':['column','channel'],
        'help':"""for a given "column", enable triangles like enable_triangle_all.
        enable_triangle_all uses the master vector and so does not affect dfbs that have echo off (like 
        db lines in sumo 2 systems). 
        Here "column" is a number corresponding to the index in muxmaster's dfbraps list. 
        That index = 2*(dfbx2 tab index starting at 0) + (channel number from tab - 1)
        for more info see cringe/tune/muxmaster.py gatherAllCards()
        """
    },
    'enable_dummy_triangle_for_echo':{
        'fname': "rpc_enable_dummy_triangle_for_echo",
        'args': ["row", "channel"],
        'help': """ Designed to configure a row to echo the triangle onto
        a feedback line for recording into the eventual data product.
        As such, this not only enables the triangle, but also ensures that
        the PID on that line is disabled and the send mode is configured
        to return the triangle signal and the dac offset is 0.
        """
    },
    "load_configuration":{
        'fname': "rpc_load_configuration",
        'args': ["filename"],
        'help': "Command cringe to load its current configuration from a pickle file."
    },
    "set_rs_params":{
        'fname': "rpc_set_rs_params",
        'args':["widget_index", "row_index", "dc", "lohi", "tri"],
        'help': "Set the toggle buttons for one or all bad16 channels."
    },
    "set_rs_dacs":{
        'fname':'rpc_set_rs_dacs',
        'args':["widget_index", "row_index",'dac_low', 'dac_high'],
        'help': "Set the DAC values for one or all bad16 channels"
    }
}




def build_zmq_addr(host='localhost', port=CRINGE_PORT):
    return 'tcp://%s:%d' % (host, port)


class CringeControl:
    ''' class for your script to send remote commands to cringe'''

    def __init__(self, host='localhost'):
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.REQ)
        self.socket.connect(build_zmq_addr(host))

    def send(self, message):
        self.socket.send(message.encode('ascii', 'ignore'))
        reply = self.socket.recv().decode()
        return reply

    def starsend(self, cmd, *args):
        message = cmd
        for arg in args:
            message = message + " " + str(arg)
        self.socket.send(message.encode('ascii', 'ignore'))
        reply = self.socket.recv().decode()
        return reply

    def setup_crate(self):
        ''' This command was in cringe before I added this module'''
        command = 'setup_crate'
        reply = self.send(command)
        return reply

    def full_tune(self):
        ''' This command was in cringe before I added this module'''
        command = 'full_tune'
        reply = self.send(command)
        return reply

    def set_tower_channel(self, cardname, bayname, dacvalue):
        return self.send(' '.join(
            ('set_tower_channel', cardname, bayname, str(int(dacvalue)))))

    def set_channel_offset(self, col, row, a_or_b, dac):
        a_or_b = a_or_b.lower()
        assert a_or_b=="a" or a_or_b=="b"
        return self.send(' '.join(
            ('set_channel_offset', col, row, a_or_b, str(int(dac)))))

    def set_tower_card_all_channels(self, cardname, dacvalue):
        return self.send(' '.join(
            ('set_tower_card_all_channels', cardname, dacvalue)))

    def relock_fba(self, col, row):
        return self.send(' '.join(
            ('relock_fba', str(int(col)), str(int(row)))))

    def relock_fbb(self, col, row):
        return self.send(' '.join(
            ('relock_fbb', str(int(col)), str(int(row)))))

    def set_arl_off(self, col):
        return self.send(" ".join(('set_arl_off', str(int(col)))))

    def set_fba_offset(self, col, fba_offset):
        return self.send(" ".join(
            ("set_fba_offset", str(int(col)), str(int(fba_offset)))))

    def set_fb_i(self, col, fb_i):
        return self.send(" ".join(("set_fb_i", str(int(col)), str(int(fb_i)))))

    def relock_all_locked_fba(self, col):
        return self.send(" ".join(("relock_all_locked_fba", str(int(col)))))

    def relock_all_locked_fbb(self, col):
        return self.send(" ".join(("relock_all_locked_fbb", str(int(col)))))

    def set_sequence_length(self, length):
        return self.send(" ".join(("set_sequence_length", str(int(length)))))

    def save_configuration(self, filename):
        return self.send(" ".join(("save_configuration",str(filename))))
        # The str is there to allow someone to pass a PosixPath in for the filename if they want

    def save_sequence(self, filename):
        return self.send(" ".join(("save_sequence",str(filename))))

    def load_configuration(self, filename):
        return self.send(" ".join(("load_configuration",str(filename))))
        # The str is there to allow someone to pass a PosixPath in for the filename if they want

    def resync(self):
        response = self.send("resync")
        time.sleep(5)
        return response

    def test(self):
        command = 'devtest'
        reply = self.send(command)
        return reply

    def feedback_lock_all(self, channel):
        return self.starsend("feedback_lock_all", channel.upper())

    def set_tri_params(self, log2_dwell, log2_num_steps, step_size):
        return self.starsend("set_tri_params", log2_dwell, log2_num_steps, step_size)

    def set_send_mode(self,channel):
        return self.starsend("set_send_mode", channel.upper())

    def enable_triangle_all(self,channel):
        return self.starsend("enable_triangle_all", channel.upper())

    def enable_triangle_column(self, column, channel):
        """
        for a given "column", enable triangles like enable_triangle_all.
        enable_triangle_all uses the master vector and so does not affect dfbs that have echo off (like 
        db lines in sumo 2 systems). 
        Here "column" is a number corresponding to the index in muxmaster's dfbraps list. 
        That index = 2*(dfbx2 tab index starting at 0) + (channel number from tab - 1)
        for more info see cringe/tune/muxmaster.py gatherAllCards()
        """
        return self.starsend("enable_triangle_column", column, channel.upper())

    def enable_dummy_triangle_for_echo(self, row, channel):
        """ Designed to configure a row to echo the triangle onto
        a feedback line for recording into the eventual data product.
        As such, this not only enables the triangle, but also ensures that
        the PID on that line is disabled and the send mode is configured
        to return the triangle signal and the dac offset is 0.
        """
        return self.starsend("enable_dummy_triangle_for_echo", row, channel.upper())

    def set_rs_params(self, widget_index="all", row_index="all", dc=False, lohi="lo", tri=False):
        """
        Set dc, lo/hi, and tri button state for some or all bad16 lines.
        Widget Index sets which RS tab to use, zero-indexed from the list of bad16 tabs.
        row_index sets which row to set.

        lo/hi should be a string of "lo" or  "hi" (or "low" or "high", case insensitive)
        and remember that it has no effect unelss DC is True

        """
        # sanitize inputs
        if dc:
            dc=1
        else:
            dc=0

        if tri:
            tri=1
        else:
            tri=0

        if lohi[0:2].lower()=="lo":
            is_hi = 0
        elif lohi[0:2].lower()=="hi":
            is_hi = 1
        else:
            raise ValueError(f"set_rs_params expects 'lo' or 'hi' for parameter 'lohi'; got {lohi}")
        
        if dc and tri and is_hi:
            warnings.warn("All 3 RS buttons were set to on. This is unusual...")

        return self.starsend("set_rs_params", widget_index, row_index, dc, is_hi, tri)

    def set_rs_dacs(self, widget_index="all", row_index="all", dac_low=0, dac_high=0):
        return self.starsend("set_rs_dacs", widget_index, row_index, dac_low, dac_high)
"""
    todo:
    (from my cringe plugin) so implementation shouldn't be too hard, since most is already implemented.

    set row select sequence??? -- no. We'll just verify the sequency by having cringe dump
    the sequence file and then making sure it's right. 
    

    done:
    load configuration files???
    enable/disable triangle 1 row (same row on all cards) **
    enable triangle for all channels on an arbitrary card (necessary for sumo2 acquisition of bias line, since those have rpc echo off)
    enable/disable triangle all rows/all cards a and/or b *
    set send mode for all rows/all cards *
    set triangle parameters
    lock all feedback a/b *
    * these make use of the MASTER VECTOR so they won't affect cards with echo off. 
        This is "important" for the sumo system that uses 2 cards for detector bias sweeping
        On the new sumo system, that will probably be reduced to 1 card? and we'll only have 1 card of DFB
    ** the way this is written in the cringe plugin, we loop over all crate widgets. Maybe we need to add a check
        to see if master vector echo is off and skip it? 
    set row select parameters
    set row select dacs

    """

def cc_help():
    help_text = []
    for cmd in CRINGE_COMMANDS:
        help_text.append('%s : %s' % (cmd, CRINGE_COMMANDS[cmd]['help']))
    return '\n'.join(help_text)


def cringe_control_commandline_main():
    ''' a commandline client for playing with this'''
    cc = CringeControl()
    print('Talk do cringe - enter a command, quit or help')
    while True:
        request_text = input('?: ')
        if request_text.lower().strip() == 'quit':
            break
        elif request_text.lower().strip() == 'help':
            print(cc_help())
            continue
        request_words = request_text.split()
        if request_words[0].lower() not in CRINGE_COMMANDS:
            print('Command %s not found' % request_words[0])
            print(cc_help())
            continue
        result = cc.send(request_text)
        print('   Reply: %s' % result)


if __name__ == '__main__':
    cringe_control_commandline_main()