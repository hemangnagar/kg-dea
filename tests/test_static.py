import re
from pathlib import Path

PAGE = (Path(__file__).parents[1] / 'inteldoc/static/index.html').read_text()


def test_cypher_examples_are_multiline_queries_without_escaped_newlines():
    block = re.search(r"const CY_EXAMPLES=(.*?);\n", PAGE, re.S).group(1)
    assert block.count('MATCH') >= 8
    assert '\\\\n' not in block  # a literal backslash-n would reach Neo4j as text and fail to parse


def test_no_classified_or_retired_handling_wording_in_the_page():
    for word in ['NOFORN', 'S//NF', 'U//FOUO', 'U//LES', 'Law Enforcement Sensitive', '(CUI)', 'Secret //']:
        assert word not in PAGE, word
