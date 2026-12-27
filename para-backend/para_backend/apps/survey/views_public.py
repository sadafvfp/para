from __future__ import annotations

from django.shortcuts import redirect, render
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .forms import SurveyForm
from .serializers import PublicSurveySubmitSerializer
from .services import get_survey_schema


def survey_view(request):
    """Server-rendered Persian HTML survey form on the public subdomain."""
    if request.method == "POST":
        form = SurveyForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("survey:survey_thanks")
    else:
        form = SurveyForm()
    return render(request, "survey/form.html", {"form": form})


class SurveySchemaPublicView(APIView):
    """Public JSON metadata (questions, choices, provinces, devices) for SPA frontends."""

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        return Response(get_survey_schema(), status=status.HTTP_200_OK)


class SurveySubmitPublicView(generics.CreateAPIView):
    """Public JSON survey submission endpoint for SPA frontends."""

    permission_classes = [AllowAny]
    serializer_class = PublicSurveySubmitSerializer
