from django.core.cache import cache
from django.core.cache.utils import make_template_fragment_key
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Libro, Resena


def borrar_cache_lista():
    """Borra el fragmento de la lista para que los cambios se vean de inmediato."""
    cache.delete(make_template_fragment_key("lista_libros"))


@receiver([post_save, post_delete], sender=Libro)
@receiver([post_save, post_delete], sender=Resena)
def libro_o_resena_cambio(sender, **kwargs):
    # Con señales se borra venga el cambio de donde venga: las vistas de la
    # Librería, el admin o el shell. En form_valid, el admin no la borraba.
    borrar_cache_lista()
