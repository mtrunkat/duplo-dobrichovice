"""Shared manual data: build steps (part order) and colours. Used by both the renders and the PDF.

The step titles and tips are the Czech text printed in the PDF.
"""

GROUND_WINDOWS = ["O-01", "O-03", "O-04", "O-05", "O-06", "O-08", "O-11", "A-01"]
UPPER_WINDOWS = ["O-02", "O-07", "O-09", "O-10"]


def layer(ids, c):
    return sorted(u for u in ids if u[0] == str(c) and u[1] == "-")


def steps(all_ids):
    """Build steps: title, subtitle, parts and tip (Czech, as printed in the PDF)."""
    return [
        dict(title="Kamenný sokl", sub="Vrstva 0 · základ domu, schody a dveře zádveří",
             ids=layer(all_ids, 0) + ["SCH", "D-01"],
             tip="Stav na Duplo podložce nebo na rovném stole. Dveře D-01 stojí od země a jsou vysoké 4 vrstvy."),
        dict(title="První vrstva zdí", sub="Vrstva 1",
             ids=layer(all_ids, 1),
             tip="Kostky do L patří do rohů. Spáry se střídají jako u cihel, takže každá kostka drží dvě pod sebou."),
        dict(title="Okna přízemí", sub="Okenní panely a okna arkýře",
             ids=GROUND_WINDOWS,
             tip="Nejdřív okna, potom kostky kolem nich. Panel nasedne na výstupky pod sebou a líc patří ven."),
        dict(title="Zdi kolem oken", sub="Vrstva 2",
             ids=layer(all_ids, 2),
             tip="Kostky vedle oken drží panely z boku. Okno samo ještě volně stojí, zajistí ho až vrstva 4."),
        dict(title="Třetí vrstva", sub="Vrstva 3",
             ids=layer(all_ids, 3),
             tip="Okna přízemí jsou vysoká dvě vrstvy, a tak je tahle vrstva obchází."),
        dict(title="Stříšky", sub="Zádveří a arkýř",
             ids=["T-01", "T-02"],
             tip="Stříšky mají zespodu kulaté díry a nasadí se na výstupky zádveří a arkýře."),
        dict(title="Pás s nápisem", sub="Vrstva 4 · BLAŽENKA",
             ids=layer(all_ids, 4),
             tip="Tahle vrstva přikryje okna přízemí a zamkne je na místě. Nápis vede přes několik kostek, dej pozor na pořadí písmen."),
        dict(title="Střecha křídla", sub="Velká střecha S-01",
             ids=["S-01"],
             tip="Střecha křídla musí přijít dřív než patro věže, protože okapová římsa věže nad ní přečnívá."),
        dict(title="Okna patra", sub="Okenní panely věže",
             ids=UPPER_WINDOWS,
             tip="Stejně jako v přízemí: nejdřív okna, pak kostky kolem nich."),
        dict(title="Patro věže", sub="Vrstva 5",
             ids=layer(all_ids, 5),
             tip="Zbytek domu teď roste jen ve věži."),
        dict(title="Pod střechou", sub="Vrstva 6 · okapová římsa",
             ids=layer(all_ids, 6),
             tip="Kostky s římsou dokončí zdi věže kolem oken patra a tvoří její okap. Okna nahoře přikryje střecha."),
        dict(title="Střecha věže", sub="Poslední díl S-02",
             ids=["S-02"],
             tip="Hotovo! Obě střechy jdou sundat a dovnitř se dá hrát."),
    ]


# colours (RGB 0–1)
PAPER = (0.961, 0.945, 0.918)       # #F5F1EA
INK = (0.122, 0.165, 0.180)         # #1F2A2E
ACCENT = (0.784, 0.333, 0.239)      # #C8553D terracotta
SAGE = (0.486, 0.604, 0.510)        # #7C9A82
OCHRE = (0.851, 0.643, 0.255)       # #D9A441
LINE = (0.847, 0.816, 0.769)        # #D8D0C4
MUTED = (0.42, 0.45, 0.46)
FILAMENT = (0.88, 0.85, 0.79)       # colour of printed parts in the renders
