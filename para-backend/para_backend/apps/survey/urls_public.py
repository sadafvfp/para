from django.urls import path
from django.views.generic import TemplateView

from .views_public import (
    SurveySchemaPublicView,
    SurveySubmitPublicView,
    survey_view,
)

app_name = "survey"

urlpatterns = [
    path("", survey_view, name="survey"),
    path(
        "thanks/",
        TemplateView.as_view(template_name="survey/thanks.html"),
        name="survey_thanks",
    ),
    path("api/schema/", SurveySchemaPublicView.as_view(), name="survey-schema"),
    path("api/submissions/", SurveySubmitPublicView.as_view(), name="survey-submit"),
]
