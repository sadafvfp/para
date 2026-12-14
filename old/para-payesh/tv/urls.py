from django.urls import path
from . import views

urlpatterns = [
    # path("sadaf", views.sadaf, name="sadaf"),
    path("PAGA", views.get_paga, name="get_paga"),
    path("showpaga", views.show_paga, name="show_paga"),
    path("", views.getData, name="getdata"),
    
    
    

]
