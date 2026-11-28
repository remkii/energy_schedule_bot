from parser_dtek import parse_data
REGIONS = {
    "kyiv_oblast": {
        "name": "Київська область",
        "groups": [f"GPV{n}.{k}" for n in range(1, 7) for k in (1, 2)],
    },
}

def select_parser(region):
    if region == "kyiv_oblast":
        return parse_data()
    else:
        return False