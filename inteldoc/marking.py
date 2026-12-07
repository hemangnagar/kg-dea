"""Handling labels shown to users.

The workbench runs in an unclassified environment, so nothing it displays uses classified-system markings. The corpus
keeps its two internal access tiers (stored as 'S' and 'U' with their control codes, which the published archive and
the filters rely on); this module is the single place that turns them into the labels people see:

    restricted tier ('S', or partner data under LES control)  ->  Unclassified//FOUO (the higher level)
    everything else ('U', with or without FOUO)               ->  Unclassified

Change the scheme here and every screen, export, brief and served XML follows.
"""

RESTRICTED, OPEN = 'Unclassified//FOUO', 'Unclassified'
PLAIN = OPEN  # paragraphs with no caveat read the same as the open level
NAMES = {RESTRICTED: 'Unclassified//FOUO: available to authorized users only', OPEN: 'Unclassified: available to everyone'}
PERSONAS = {'secret': 'Unclassified//FOUO', 'unclassified': 'Unclassified'}
PERSONA_SHORT = {'secret': RESTRICTED, 'unclassified': OPEN}


def label(classification, controls=''):
    controls = controls if isinstance(controls, str) else ','.join(controls or [])
    return RESTRICTED if classification == 'S' or 'LES' in (controls or '') else OPEN
