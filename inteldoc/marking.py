"""Handling labels shown to users.

The workbench runs in an unclassified environment, so nothing it displays uses classified-system markings. The corpus
keeps its two internal access tiers (stored as 'S' and 'U' with their control codes, which the published archive and
the filters rely on); this module is the single place that turns them into the labels people see:

    restricted tier ('S', or partner data under LES control)  ->  Unclassified
    everything else ('U', with or without FOUO)               ->  Public

Change the scheme here and every screen, export, brief and served XML follows.
"""

RESTRICTED, OPEN = 'Unclassified', 'Public'
PLAIN = OPEN  # paragraphs with no caveat read the same as the open level
NAMES = {RESTRICTED: 'Unclassified: available to cleared users only', OPEN: 'Public: available to everyone'}
PERSONAS = {'secret': 'Unclassified', 'unclassified': 'Public'}
PERSONA_SHORT = {'secret': RESTRICTED, 'unclassified': OPEN}


def label(classification, controls=''):
    controls = controls if isinstance(controls, str) else ','.join(controls or [])
    return RESTRICTED if classification == 'S' or 'LES' in (controls or '') else OPEN
