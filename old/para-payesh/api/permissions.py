from rest_framework.permissions import BasePermission

class GranularityPermission(BasePermission):
    message = "You are not allowed to use granularity=0."

    def has_permission(self, request, view):
        granularity = request.query_params.get("granularity")
        if not granularity:
            granularity = view.kwargs.get("granularity",None)

        # Only check when granularity is exactly "0"
        if granularity is not None and str(granularity) == "0":

            # User always has a profile because of OneToOne
            profile = request.user.profile

            if not profile.is_company_member: 
                return False

        return True