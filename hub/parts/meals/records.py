"""What he ate, drank and took between two moments, for whoever judges his day (the "day records" hook)."""

from ... import clock
from . import entries, store


def since(start, until):
    doses, loose = {}, []
    for dose in store.creatine_doses(clock.day_of(start).isoformat(), clock.day_of(until).isoformat()):
        if dose["meal_id"] is not None:
            doses.setdefault(dose["meal_id"], []).append(dose["ml"])
        elif start <= dose["ts"] <= until and not dose["estimated"]:
            loose.append({"at": dose["ts"], "what": f"creatine, {dose['ml']:g} ml"})
    out = []
    for meal in store.meals(since=start, until=until):
        shown, taken = entries.shape(meal), doses.get(meal["id"])
        creatine = f", with creatine: {' + '.join(f'{ml:g} ml' for ml in taken)}" if taken else ""
        out.append({"at": meal["ts"], "what": f"{shown['kind']}: {shown['what']}{creatine}"})
    return out + loose
