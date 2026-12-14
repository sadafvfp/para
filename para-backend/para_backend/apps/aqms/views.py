from django.shortcuts import render

# Create your views here.
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.response import Response
from rest_framework.permissions import AllowAny


@api_view(["POST"])
@permission_classes([AllowAny])
def login(request):
    return Response(
        {"access_token": "sadaf", "token_type": "bearer", "expires_in": 1800}
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def insert(request):
    return Response({"data": request.data["Data"]})
