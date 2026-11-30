"""Handling labels shown to users.

The workbench runs in an unclassified environment, so nothing it displays uses classified-system markings. The corpus
keeps its two internal access tiers (stored as 'S' and 'U' with their control codes, which the published archive and
the filters rely on); this module is the single place that turns them into the labels people see:

    restricted tier ('S', or anything carrying LES)  ->  LES   Law Enforcement Sensitive
    'U' with FOUO                                     ->  CUI   Controlled Unclassified Information
    'U' with no control                               ->  U

Change the scheme here and every screen, export, brief and served XML follows.
"""

RESTRICTED, OPEN, PLAIN = 'LES', 'CUI', 'U'
NAMES = {RESTRICTED: 'Law Enforcement Sensitive', OPEN: 'Controlled Unclassified Information', PLAIN: 'Unclassified, no handling caveat'}
PERSONAS = {'secret': 'Law Enforcement Sensitive (LES)', 'unclassified': 'Controlled Unclassified (CUI)'}
PERSONA_SHORT = {'secret': RESTRICTED, 'unclassified': OPEN}


def label(classification, controls=''):
    controls = controls if isinstance(controls, str) else ','.join(controls or [])
    if classification == 'S' or 'LES' in (controls or ''):
        return RESTRICTED
    return OPEN if 'FOUO' in (controls or '') else PLAIN
