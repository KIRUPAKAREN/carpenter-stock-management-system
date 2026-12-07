from django.db import connections
from django.db.utils import OperationalError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthCheckView(APIView):
    """Lightweight health endpoint verifying Django, DRF, and PostgreSQL connectivity."""

    permission_classes = [AllowAny]

    def get(self, request):
        db_connected = False
        db_error = None
        try:
            with connections['default'].cursor() as cursor:
                cursor.execute('SELECT 1;')
                cursor.fetchone()
            db_connected = True
        except OperationalError as exc:
            db_error = str(exc)

        payload = {
            'status': 'ok' if db_connected else 'degraded',
            'database': 'connected' if db_connected else 'disconnected',
        }
        if db_error and request.user.is_staff:
            payload['detail'] = db_error

        http_status = (
            status.HTTP_200_OK
            if db_connected
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(payload, status=http_status)
