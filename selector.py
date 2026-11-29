from parser_dtek import parse_data
from parser_oeif import parse_oe_if

REGIONS = {
    "kyiv_oblast": {
        "name": "Київська область",
        "groups": [f"GPV{n}.{k}" for n in range(1, 7) for k in (1, 2)],
    },
    "if_oblast": {
        "name": "Івано-Франківська область",
        "groups": [f"{n}.{k}" for n in range(1, 7) for k in (1, 2)],
    }
}


def select_parser(region):
    if region == "kyiv_oblast":
        return parse_data()
    elif region == "if_oblast":
        groups = REGIONS["if_oblast"]["groups"]
        return parse_oe_if(groups)
    else:
        return False
