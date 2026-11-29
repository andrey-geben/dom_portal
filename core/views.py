from django.shortcuts import render

from core.models import House, Premise
from meters.models import Meter, Reading


def home(request):
    house = House.objects.first()
    context = {"house": house}
    if house:
        premises = house.premises.all()
        context.update(
            {
                "apartments": premises.filter(kind=Premise.Kind.APARTMENT).count(),
                "premises_total": premises.count(),
                "meters": Meter.objects.filter(premise__house=house).count(),
                "readings": Reading.objects.filter(meter__premise__house=house).count(),
            }
        )
    return render(request, "core/home.html", context)
