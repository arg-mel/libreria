from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AdminUserCreationForm,
    UserChangeForm,
    UserCreationForm,
)


class FormularioCreacionUsuario(UserCreationForm):
    """Formulario público de registro (sin el campo usable_password del admin)."""

    class Meta:
        model = get_user_model()
        fields = ("email", "username", "fecha_nacimiento")


class FormularioCreacionUsuarioAdmin(AdminUserCreationForm):
    """Formulario para agregar usuarios desde el admin (Django 5.1+)."""

    class Meta:
        model = get_user_model()
        fields = ("email", "username", "fecha_nacimiento")


class FormularioCambioUsuario(UserChangeForm):
    class Meta:
        model = get_user_model()
        fields = ("email", "username", "fecha_nacimiento")
