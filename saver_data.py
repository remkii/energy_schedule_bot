from models import save_schedule
from selector import REGIONS, select_parser


def save_schedule_data():
    changed = {}
    for region in REGIONS:
        fact = select_parser(region)
        if not fact or not fact.get("data"):
            continue
        for day, day_data in fact["data"].items():
            for group in REGIONS[region]["groups"]:
                slots = day_data.get(group)
                if not slots:
                    continue
                status = save_schedule(region=region,
                                       group_name=group,
                                       day=int(day),
                                       slots=slots,
                                       site_update=fact["update"],
                                       )
                if status in ("new", "changed"):
                    changed.setdefault(region, {}).setdefault(group, []).append(int(day))
    return changed