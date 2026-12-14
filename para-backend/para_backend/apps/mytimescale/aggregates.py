from django.db.models import Func, FloatField


class Interpolate(Func):
    function = "interpolate"
    output_field = FloatField()
