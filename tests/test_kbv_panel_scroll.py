"""Layout contracts for the dsh-kb-viz main panel scroll container."""

from pathlib import Path


CLIENT = Path(__file__).resolve().parents[1] / "src" / "kb_viz_client.js"


def test_main_panel_scrolls_for_non_wiki_tabs_and_compacts_spacing():
    source = CLIENT.read_text(encoding="utf-8")

    # The DSH host clips panel overflow; non-wiki tabs must own a bounded scroll container.
    assert "const scrollPanel = tab !== 'wiki';" in source
    for token in (
        "height: '100%'",
        "overflowY: 'auto'",
        "overflowX: 'hidden'",
        "alignContent: 'start'",
        "gridAutoRows: 'max-content'",
        "boxSizing: 'border-box'",
        "minHeight: 0",
        "scrollbarWidth: 'thin'",
    ):
        assert token in source, token
    assert "className: 'kbv-panel'" in source

    # Keep the knowledge-library wiki tab on its existing .wn-page scroll path.
    assert ".wn-page{height:100%;overflow:auto;" in source

    # Tighter card and page spacing keeps both long workbench tabs compact while scrolling.
    card_start = source.index("function Card(")
    card_end = source.index("function CardHeader(", card_start)
    card_source = source[card_start:card_end]
    assert "padding: 11" in card_source
    assert "gap: 8" in card_source
    assert "padding: '12px 14px 18px'" in source
    assert "display: 'grid', gap: 8, minWidth: 0" in source
    assert "flex: '1 1 420px', minWidth: 0, display: 'grid', gap: 8" in source
