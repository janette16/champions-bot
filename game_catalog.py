"""Registered app data only. A folder on disk never grants permission to import it."""
def entries(root, preferences):
    table={'acx':('Anime Champions X',root/'gui.py',root,'acx_reader',
                  ('queue','autoraid','raid','defense','geto','farm','gemtrip'),
                  {'CHAMPIONS_NO_UPDATE':'1'})}
    return table
