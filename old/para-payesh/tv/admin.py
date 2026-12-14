from django.contrib import admin
from . models import *

# Register your models here.
class TokeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "token",
        
    )
    readonly_fields=("token",)


admin.site.register(Toke, TokeAdmin)