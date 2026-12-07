from django.contrib.auth import get_user_model, login, logout
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import (
    CustomerRegisterSerializer,
    LoginSerializer,
    ShopOwnerRegisterSerializer,
    ShopUserManageSerializer,
    ShopUserUpdateSerializer,
    UserSerializer,
)
from apps.core.permissions import IsActiveShopUser, IsShopOwner

User = get_user_model()


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CSRFTokenView(APIView):
    """Sets the CSRF cookie for Django Templates or future PWA frontend clients."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({'detail': 'CSRF cookie set.'}, status=status.HTTP_200_OK)


class ShopOwnerRegisterView(APIView):
    """Creates a new carpenter shop and its initial Shop Owner account."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ShopOwnerRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                'message': 'Shop and owner account registered successfully.',
                'user': UserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class CustomerRegisterView(APIView):
    permission_classes = [AllowAny]

    @transaction.atomic
    def post(self, request):
        serializer = CustomerRegisterSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({'message': 'Customer registered successfully.', 'user': UserSerializer(user).data}, status=201)


class LoginView(APIView):
    """Authenticates a user by email and password and starts a Django session."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        login(request, user)
        return Response(
            {
                'message': 'Login successful.',
                'user': UserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    """Ends the current authenticated session."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({'message': 'Logout successful.'}, status=status.HTTP_200_OK)


class CurrentUserView(APIView):
    """Returns the currently logged-in user's profile, role, and shop."""

    permission_classes = [IsActiveShopUser]

    def get(self, request):
        return Response(UserSerializer(request.user).data, status=status.HTTP_200_OK)


class ShopUserListCreateView(generics.ListCreateAPIView):
    """Allows a Shop Owner to list or create manager/staff users within their own shop."""

    permission_classes = [IsShopOwner]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ShopUserManageSerializer
        return UserSerializer

    def get_queryset(self):
        return User.objects.filter(shop_id=self.request.user.shop_id).select_related('shop')


class ShopUserDetailView(generics.RetrieveUpdateAPIView):
    """Allows a Shop Owner to view or update a user within their own shop."""

    permission_classes = [IsShopOwner]

    def get_serializer_class(self):
        if self.request.method in ('PUT', 'PATCH'):
            return ShopUserUpdateSerializer
        return UserSerializer

    def get_queryset(self):
        return User.objects.filter(shop_id=self.request.user.shop_id).select_related('shop')
