from django.urls import path
from django.views.generic import TemplateView

from . import views

urlpatterns = [
    path("", views.survey_view, name="survey"),
    path(
        "thanks/",
        TemplateView.as_view(template_name="survey/thanks.html"),
        name="survey_thanks",
    ),
    path(
        "submissions/<int:pk>/pdf/",
        views.submission_pdf,
        name="submission_pdf",
    ),
]

app_name = "survey"