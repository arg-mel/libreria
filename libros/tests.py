import io
from decimal import Decimal
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.http import urlencode
from PIL import Image

from .models import Libro, Resena


class PruebasLibros(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lectora = get_user_model().objects.create_user(
            username="lectora", email="lectora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00"
        )
        cls.resena = Resena.objects.create(
            libro=cls.libro,
            autor=cls.lectora,
            calificacion=5,
            comentario="Una obra maestra.",
        )

    def setUp(self):
        # La caché en memoria dura toda la corrida: cada prueba empieza sin la lista guardada.
        cache.clear()

    def test_libro(self):
        self.assertEqual(str(self.libro), "Pedro Páramo")
        self.assertEqual(self.libro.autor, "Juan Rulfo")
        self.assertEqual(str(self.libro.precio), "189.00")
        self.assertEqual(self.libro.calificacion_promedio(), 5)

    def test_lista_libros(self):
        respuesta = self.client.get(reverse("lista_libros"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Pedro Páramo")
        self.assertTemplateUsed(respuesta, "libros/lista_libros.html")

    def test_lista_en_orden_alfabetico(self):
        Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        respuesta = self.client.get(reverse("lista_libros"))
        titulos = [libro.titulo for libro in respuesta.context["libros"]]
        self.assertEqual(titulos, ["Aura", "Pedro Páramo"])

    def test_lista_muestra_promedio(self):
        respuesta = self.client.get(reverse("lista_libros"))
        self.assertContains(respuesta, "★ 5.0")

    def test_detalle_libro(self):
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Juan Rulfo")
        self.assertContains(respuesta, "Una obra maestra.")
        self.assertContains(respuesta, "Inicia sesión")
        self.assertTemplateUsed(respuesta, "libros/detalle_libro.html")

    def test_libro_inexistente(self):
        respuesta = self.client.get("/libros/12345678-1234-1234-1234-123456789012/")
        self.assertEqual(respuesta.status_code, 404)


class PruebasResenas(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lector = get_user_model().objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Aura", autor="Carlos Fuentes", precio="159.00"
        )
        cls.url = reverse("nueva_resena", args=[cls.libro.pk])
        cls.datos = {"calificacion": "4", "comentario": "Breve y extraña."}

    def test_sin_sesion_redirige_al_login(self):
        respuesta = self.client.post(self.url, self.datos)
        url_login = f"{reverse('account_login')}?{urlencode({'next': self.url})}"
        self.assertRedirects(respuesta, url_login)
        self.assertEqual(Resena.objects.count(), 0)

    def test_publicar_resena(self):
        self.client.force_login(self.lector)
        respuesta = self.client.post(self.url, self.datos)
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        resena = Resena.objects.get()
        self.assertEqual(resena.autor, self.lector)
        self.assertEqual(resena.libro, self.libro)
        self.assertEqual(resena.calificacion, 4)

    def test_solo_una_resena_por_lector(self):
        self.client.force_login(self.lector)
        self.client.post(self.url, self.datos)
        respuesta = self.client.post(self.url, self.datos)
        self.assertContains(respuesta, "Ya escribiste una reseña de este libro.")
        self.assertContains(respuesta, "(1 reseña)")
        self.assertEqual(Resena.objects.count(), 1)

    def test_get_no_permitido(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 405)

    def test_restriccion_en_la_base_de_datos(self):
        Resena.objects.create(
            libro=self.libro, autor=self.lector, calificacion=4, comentario="Una."
        )
        with self.assertRaises(IntegrityError):
            Resena.objects.create(
                libro=self.libro, autor=self.lector, calificacion=2, comentario="Dos."
            )


class PruebasEditarResena(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.autora = Usuario.objects.create_user(
            username="autora", email="autora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.otro = Usuario.objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Aura", autor="Carlos Fuentes", precio="159.00"
        )
        cls.resena = Resena.objects.create(
            libro=cls.libro, autor=cls.autora, calificacion=3, comentario="Regular."
        )
        cls.url = reverse("editar_resena", args=[cls.resena.pk])

    def test_autora_ve_boton_editar(self):
        self.client.force_login(self.autora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url)

    def test_otro_lector_no_ve_boton_editar(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, self.url)

    def test_autora_edita_su_resena(self):
        self.client.force_login(self.autora)
        respuesta = self.client.post(
            self.url, {"calificacion": "5", "comentario": "La releí: excelente."}
        )
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.calificacion, 5)
        self.assertEqual(self.resena.comentario, "La releí: excelente.")

    def test_otro_lector_no_puede_editar(self):
        self.client.force_login(self.otro)
        respuesta = self.client.post(
            self.url, {"calificacion": "1", "comentario": "Cambiada."}
        )
        self.assertEqual(respuesta.status_code, 403)
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.comentario, "Regular.")

    def test_sin_sesion_redirige_al_login(self):
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse("account_login"), respuesta["Location"])


MEDIA_DE_PRUEBA = tempfile.mkdtemp()


def imagen_de_prueba(nombre="portada.jpg"):
    archivo = io.BytesIO()
    Image.new("RGB", (40, 60), "brown").save(archivo, "JPEG")
    return SimpleUploadedFile(nombre, archivo.getvalue(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=MEDIA_DE_PRUEBA)
class PruebasPortadas(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.empleada = Usuario.objects.create_user(
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        catalogo = Group.objects.create(name="Catálogo")
        catalogo.permissions.add(Permission.objects.get(codename="add_libro"))
        cls.empleada.groups.add(catalogo)
        cls.lector = Usuario.objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.url = reverse("nuevo_libro")
        cls.datos = {
            "titulo": "Balún Canán",
            "autor": "Rosario Castellanos",
            "precio": "199.00",
        }

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_DE_PRUEBA, ignore_errors=True)

    def setUp(self):
        # La caché en memoria dura toda la corrida: cada prueba empieza sin la lista guardada.
        cache.clear()

    def test_sin_permiso_no_agrega_libros(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 403)

    def test_boton_agregar_solo_con_permiso(self):
        self.client.force_login(self.lector)
        self.assertNotContains(self.client.get(reverse("lista_libros")), self.url)
        self.client.force_login(self.empleada)
        self.assertContains(self.client.get(reverse("lista_libros")), self.url)

    def test_agregar_libro_con_portada(self):
        self.client.force_login(self.empleada)
        respuesta = self.client.post(
            self.url, {**self.datos, "portada": imagen_de_prueba()}
        )
        libro = Libro.objects.get(titulo="Balún Canán")
        self.assertRedirects(respuesta, libro.get_absolute_url())
        self.assertTrue(libro.portada.name.startswith("portadas/"))
        respuesta = self.client.get(libro.get_absolute_url())
        self.assertContains(respuesta, libro.portada.url)

    def test_rechaza_archivo_que_no_es_imagen(self):
        self.client.force_login(self.empleada)
        falsa = SimpleUploadedFile(
            "falsa.jpg", b"esto no es una imagen", content_type="image/jpeg"
        )
        respuesta = self.client.post(self.url, {**self.datos, "portada": falsa})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Libro.objects.exists())

    def test_rechaza_portada_muy_grande(self):
        self.client.force_login(self.empleada)
        archivo = io.BytesIO()
        ruido = Image.frombytes("RGB", (1000, 1000), os.urandom(1000 * 1000 * 3))
        ruido.save(archivo, "PNG")
        grande = SimpleUploadedFile(
            "grande.png", archivo.getvalue(), content_type="image/png"
        )
        respuesta = self.client.post(self.url, {**self.datos, "portada": grande})
        self.assertContains(respuesta, "La portada no puede pesar más de 2 MB.")

    def test_libro_sin_portada_usa_imagen_generica(self):
        libro = Libro.objects.create(**self.datos)
        imagen = "/static/img/sin-portada.svg"
        self.assertContains(self.client.get(reverse("lista_libros")), imagen)
        self.assertContains(self.client.get(libro.get_absolute_url()), imagen)

    def test_miniatura_en_el_admin(self):
        admin = get_user_model().objects.create_superuser(
            username="jefa", email="jefa@ejemplo.mx", password="Clave-segura-2026"
        )
        self.client.force_login(self.empleada)
        self.client.post(self.url, {**self.datos, "portada": imagen_de_prueba()})
        libro = Libro.objects.get()
        self.client.force_login(admin)
        respuesta = self.client.get(reverse("admin:libros_libro_changelist"))
        self.assertContains(respuesta, f'<img src="{libro.portada.url}" width="30"')


class PruebasPermisosResenas(TestCase):
    """Los tres casos: autora, moderadora y otro lector."""

    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.autora = Usuario.objects.create_user(
            username="autora", email="autora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.otro = Usuario.objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.moderadora = Usuario.objects.create_user(
            username="moderadora",
            email="moderadora@ejemplo.mx",
            password="Clave-segura-2026",
        )
        cls.moderadora.user_permissions.add(
            Permission.objects.get(codename="moderar_resenas")
        )
        cls.libro = Libro.objects.create(
            titulo="Aura", autor="Carlos Fuentes", precio="159.00"
        )
        cls.resena = Resena.objects.create(
            libro=cls.libro, autor=cls.autora, calificacion=4, comentario="Breve y extraña."
        )
        cls.url_eliminar = reverse("eliminar_resena", args=[cls.resena.pk])
        cls.url_editar = reverse("editar_resena", args=[cls.resena.pk])
        cls.datos = {"calificacion": "1", "comentario": "Cambiada."}

    def test_permiso_propio(self):
        self.assertTrue(self.moderadora.has_perm("libros.moderar_resenas"))
        self.assertFalse(self.otro.has_perm("libros.moderar_resenas"))

    # Autora: ve ambos botones, edita y elimina
    def test_autora_ve_editar_y_eliminar(self):
        self.client.force_login(self.autora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url_editar)
        self.assertContains(respuesta, self.url_eliminar)

    def test_autora_elimina_su_resena(self):
        self.client.force_login(self.autora)
        respuesta = self.client.post(self.url_eliminar, follow=True)
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.assertContains(respuesta, "Se eliminó la reseña.")
        self.assertFalse(Resena.objects.exists())

    # Moderadora: solo elimina, no edita
    def test_moderadora_ve_eliminar_pero_no_editar(self):
        self.client.force_login(self.moderadora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url_eliminar)
        self.assertNotContains(respuesta, self.url_editar)

    def test_moderadora_no_puede_editar(self):
        self.client.force_login(self.moderadora)
        respuesta = self.client.post(self.url_editar, self.datos)
        self.assertEqual(respuesta.status_code, 403)
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.comentario, "Breve y extraña.")

    def test_moderadora_elimina_cualquier_resena(self):
        self.client.force_login(self.moderadora)
        respuesta = self.client.get(self.url_eliminar)
        self.assertContains(respuesta, "Breve y extraña.")
        self.client.post(self.url_eliminar)
        self.assertFalse(Resena.objects.exists())

    # Otro lector: ni ve botones ni puede editar o eliminar
    def test_otro_lector_no_ve_botones(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, self.url_editar)
        self.assertNotContains(respuesta, self.url_eliminar)

    def test_otro_lector_no_puede_eliminar(self):
        self.client.force_login(self.otro)
        respuesta = self.client.post(self.url_eliminar)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTemplateUsed(respuesta, "403.html")
        self.assertTrue(Resena.objects.exists())

    def test_otro_lector_no_puede_editar(self):
        self.client.force_login(self.otro)
        respuesta = self.client.post(self.url_editar, self.datos)
        self.assertEqual(respuesta.status_code, 403)


@override_settings(MEDIA_ROOT=MEDIA_DE_PRUEBA)
class PruebasPermisosLibros(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        call_command("crear_grupos", stdout=io.StringIO())
        cls.catalogo = Usuario.objects.create_user(
            username="pedro", email="pedro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.catalogo.groups.add(Group.objects.get(name="Catálogo"))
        cls.lector = Usuario.objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Aura", autor="Carlos Fuentes", precio="159.00"
        )
        Resena.objects.create(
            libro=cls.libro, autor=cls.lector, calificacion=4, comentario="Breve."
        )
        cls.url_editar = reverse("editar_libro", args=[cls.libro.pk])
        cls.url_eliminar = reverse("eliminar_libro", args=[cls.libro.pk])

    def test_anonimo_va_al_login(self):
        respuesta = self.client.get(reverse("nuevo_libro"))
        url_login = (
            f"{reverse('account_login')}?{urlencode({'next': reverse('nuevo_libro')})}"
        )
        self.assertRedirects(respuesta, url_login)

    def test_catalogo_ve_botones_de_libro(self):
        self.client.force_login(self.catalogo)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url_editar)
        self.assertContains(respuesta, self.url_eliminar)

    def test_lector_no_ve_botones_de_libro(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, self.url_editar)
        self.assertNotContains(respuesta, self.url_eliminar)

    def test_catalogo_edita_libro(self):
        self.client.force_login(self.catalogo)
        respuesta = self.client.post(
            self.url_editar,
            {"titulo": "Aura", "autor": "Carlos Fuentes", "precio": "175.00"},
        )
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.libro.refresh_from_db()
        self.assertEqual(str(self.libro.precio), "175.00")

    def test_lector_no_edita_libro(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.url_editar)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTemplateUsed(respuesta, "403.html")

    def test_catalogo_elimina_libro_y_sus_resenas(self):
        self.client.force_login(self.catalogo)
        respuesta = self.client.post(self.url_eliminar)
        self.assertRedirects(respuesta, reverse("lista_libros"))
        self.assertFalse(Libro.objects.exists())
        self.assertFalse(Resena.objects.exists())

    def test_lector_no_elimina_libro(self):
        self.client.force_login(self.lector)
        respuesta = self.client.post(self.url_eliminar)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(Libro.objects.exists())


class PruebasCrearGrupos(TestCase):
    def test_crea_grupos_con_permisos(self):
        call_command("crear_grupos", stdout=io.StringIO())
        catalogo = Group.objects.get(name="Catálogo")
        moderacion = Group.objects.get(name="Moderación")
        self.assertEqual(
            set(catalogo.permissions.values_list("codename", flat=True)),
            {"add_libro", "change_libro", "delete_libro", "view_libro"},
        )
        self.assertEqual(
            list(moderacion.permissions.values_list("codename", flat=True)),
            ["moderar_resenas"],
        )

    def test_se_puede_ejecutar_dos_veces(self):
        salida = io.StringIO()
        call_command("crear_grupos", stdout=salida)
        call_command("crear_grupos", stdout=salida)
        self.assertEqual(Group.objects.count(), 2)
        self.assertIn("ya existía", salida.getvalue())


class PruebasBusqueda(TestCase):
    @classmethod
    def setUpTestData(cls):
        Libro.objects.create(titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00")
        Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.url = reverse("busqueda")

    def buscar(self, consulta, **otros):
        return self.client.get(self.url, {"q": consulta, **otros})

    def test_por_titulo_sin_acentos_ni_mayusculas(self):
        respuesta = self.buscar("PARAMO")
        self.assertContains(respuesta, "Pedro Páramo")
        self.assertNotContains(respuesta, "Aura")

    def test_por_autor(self):
        respuesta = self.buscar("fuentes")
        self.assertContains(respuesta, "Aura")
        self.assertNotContains(respuesta, "Pedro Páramo")

    def test_sin_resultados(self):
        respuesta = self.buscar("Cervantes")
        self.assertContains(respuesta, "No encontramos libros con «Cervantes»")

    def test_consulta_vacia(self):
        respuesta = self.buscar("   ")
        self.assertContains(respuesta, "Escribe parte del título o del autor")
        self.assertEqual(len(respuesta.context["libros"]), 0)

    def test_la_consulta_se_escapa(self):
        respuesta = self.buscar("<b>hola</b>")
        self.assertContains(respuesta, "&lt;b&gt;hola&lt;/b&gt;")
        self.assertNotContains(respuesta, "<b>hola</b>")

    # Reto: precio máximo opcional
    def test_precio_maximo(self):
        respuesta = self.buscar("", max="170")
        self.assertContains(respuesta, "Aura")
        self.assertNotContains(respuesta, "Pedro Páramo")

    def test_precio_maximo_con_consulta(self):
        respuesta = self.buscar("r", max="170")
        self.assertContains(respuesta, "Aura")
        self.assertNotContains(respuesta, "Pedro Páramo")

    def test_precio_maximo_invalido_se_ignora(self):
        for valor in ["abc", "-5", "NaN", ""]:
            respuesta = self.buscar("paramo", max=valor)
            self.assertContains(respuesta, "Pedro Páramo")
            self.assertIsNone(respuesta.context["maximo"])


class PruebasPaginacionBusqueda(TestCase):
    @classmethod
    def setUpTestData(cls):
        for numero in range(1, 13):
            Libro.objects.create(
                titulo=f"Novela {numero:02d}", autor="Autora", precio="100.00"
            )
        cls.url = reverse("busqueda")

    def test_diez_por_pagina(self):
        respuesta = self.client.get(self.url, {"q": "novela"})
        self.assertEqual(len(respuesta.context["libros"]), 10)
        self.assertTrue(respuesta.context["is_paginated"])

    def test_enlaces_conservan_la_consulta(self):
        respuesta = self.client.get(self.url, {"q": "novela", "max": "150"})
        self.assertContains(respuesta, "?q=novela&amp;max=150&amp;page=2")

    def test_segunda_pagina(self):
        respuesta = self.client.get(self.url, {"q": "novela", "page": "2"})
        self.assertContains(respuesta, "Novela 11")
        self.assertContains(respuesta, "Novela 12")
        self.assertNotContains(respuesta, "Novela 01")
        self.assertContains(respuesta, "?q=novela&amp;page=1")


class PruebasRendimiento(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.libro = Libro.objects.create(
            titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00"
        )
        for n in range(5):
            lector = get_user_model().objects.create_user(
                username=f"lector{n}",
                email=f"lector{n}@ejemplo.mx",
                password="Clave-segura-2026",
            )
            Resena.objects.create(
                libro=cls.libro, autor=lector, calificacion=4, comentario="Muy bueno."
            )

    def setUp(self):
        cache.clear()

    def test_detalle_con_consultas_fijas(self):
        with self.assertNumQueries(3):
            respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, "lector4")

    def test_lista_con_promedio_en_una_consulta(self):
        with self.assertNumQueries(1):
            respuesta = self.client.get(reverse("lista_libros"))
        self.assertContains(respuesta, "★ 4.0")

    def test_la_lista_sale_de_la_cache(self):
        self.client.get(reverse("lista_libros"))
        # bulk_create no dispara las señales: simula un cambio que la caché no ve.
        Libro.objects.bulk_create(
            [Libro(titulo="Aura", autor="Carlos Fuentes", precio="159.00")]
        )
        with self.assertNumQueries(0):
            respuesta = self.client.get(reverse("lista_libros"))
        self.assertNotContains(respuesta, "Aura")
        cache.clear()
        self.assertContains(self.client.get(reverse("lista_libros")), "Aura")

    # Reto: estrellas en la búsqueda
    def test_busqueda_con_estrellas_en_una_consulta(self):
        # 1 consulta para los libros con su promedio (annotate) + 1 COUNT del
        # paginador (reto de la Práctica 13). Sin annotate no habría estrellas;
        # con un N+1 serían 3 o más.
        with self.assertNumQueries(2):
            respuesta = self.client.get(reverse("busqueda"), {"q": "paramo"})
        self.assertContains(respuesta, "★ 4.0")


class PruebasCacheDeLaLista(TestCase):
    """Reto: un libro o una reseña nuevos aparecen sin esperar a que caduque."""

    @classmethod
    def setUpTestData(cls):
        cls.libro = Libro.objects.create(
            titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00"
        )
        cls.empleada = get_user_model().objects.create_user(
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.empleada.user_permissions.add(Permission.objects.get(codename="add_libro"))
        cls.lector = get_user_model().objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )

    def setUp(self):
        cache.clear()
        self.assertNotContains(self.client.get(reverse("lista_libros")), "Aura")

    def test_libro_nuevo_aparece_de_inmediato(self):
        self.client.force_login(self.empleada)
        self.client.post(
            reverse("nuevo_libro"),
            {"titulo": "Aura", "autor": "Carlos Fuentes", "precio": "159.00"},
        )
        self.assertContains(self.client.get(reverse("lista_libros")), "Aura")

    def test_resena_nueva_aparece_de_inmediato(self):
        self.assertNotContains(self.client.get(reverse("lista_libros")), "★")
        self.client.force_login(self.lector)
        self.client.post(
            reverse("nueva_resena", args=[self.libro.pk]),
            {"calificacion": 5, "comentario": "Excelente."},
        )
        self.assertContains(self.client.get(reverse("lista_libros")), "★ 5.0")

    def test_cambios_desde_el_admin_tambien_borran_la_cache(self):
        # El admin no pasa por las vistas de la Librería: lo cubren las señales.
        Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        self.assertContains(self.client.get(reverse("lista_libros")), "Aura")
        Libro.objects.filter(titulo="Aura").get().delete()
        self.assertNotContains(self.client.get(reverse("lista_libros")), "Aura")


class PruebasRevisionDeVistas(TestCase):
    """Reto 4.10: revisión de todas las vistas que muestran o cambian datos."""

    @classmethod
    def setUpTestData(cls):
        cls.lector = get_user_model().objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00"
        )
        cls.resena = Resena.objects.create(
            libro=cls.libro, autor=cls.lector, calificacion=5, comentario="Muy bueno."
        )

    def test_vistas_que_cambian_datos_exigen_sesion(self):
        urls = [
            ("get", reverse("nuevo_libro")),
            ("get", reverse("editar_libro", args=[self.libro.pk])),
            ("get", reverse("eliminar_libro", args=[self.libro.pk])),
            ("post", reverse("nueva_resena", args=[self.libro.pk])),
            ("get", reverse("editar_resena", args=[self.resena.pk])),
            ("get", reverse("eliminar_resena", args=[self.resena.pk])),
            ("get", reverse("mis_ordenes")),
            ("get", reverse("orden_exito")),
            ("post", reverse("comprar_libro", args=[self.libro.pk])),
        ]
        for metodo, url in urls:
            with self.subTest(url=url):
                respuesta = getattr(self.client, metodo)(url)
                self.assertEqual(respuesta.status_code, 302)
                self.assertTrue(respuesta["Location"].startswith(reverse("account_login")))

    # Hueco 1: ?max=1e999999 o ?max=1e-999999 provocaban un error 500
    def test_precio_maximo_extremo_no_rompe_la_busqueda(self):
        for valor, esperado in [
            ("1e999999", Decimal("9999.99")),
            ("1e-999999", Decimal("0.00")),
            ("150.999", Decimal("150.99")),
        ]:
            with self.subTest(max=valor):
                respuesta = self.client.get(reverse("busqueda"), {"q": "a", "max": valor})
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta.context["maximo"], esperado)
