from django.test import SimpleTestCase
from django.urls import resolve, reverse

from .views import VistaAcercaDe, VistaInicio


class PruebasPaginaInicio(SimpleTestCase):
    def setUp(self):
        url = reverse("inicio")
        self.respuesta = self.client.get(url)

    def test_url_existe_en_ubicacion_correcta(self):
        respuesta = self.client.get("/")
        self.assertEqual(respuesta.status_code, 200)

    def test_nombre_url_pagina_inicio(self):
        self.assertEqual(self.respuesta.status_code, 200)

    def test_plantilla_pagina_inicio(self):
        self.assertTemplateUsed(self.respuesta, "inicio.html")
        self.assertTemplateUsed(self.respuesta, "_base.html")

    def test_contenido_pagina_inicio(self):
        self.assertContains(self.respuesta, "Página de inicio")

    def test_html_pagina_inicio(self):
        self.assertContains(self.respuesta, "<h1>Página de inicio</h1>", html=True, count=1)
        self.assertContains(self.respuesta, "<title>Inicio</title>", html=True)

    def test_contenido_incorrecto_pagina_inicio(self):
        self.assertNotContains(self.respuesta, "Hola, ¿estás perdido?")

    def test_url_resuelve_vista_inicio(self):
        vista = resolve("/")
        self.assertEqual(vista.func.view_class, VistaInicio)
        self.assertEqual(vista.url_name, "inicio")

    def test_pie_de_pagina_con_anio(self):
        self.assertContains(self.respuesta, '<span id="anio"></span>', html=True)

    def test_favicon_y_css_de_acerca_de(self):
        self.assertContains(self.respuesta, 'rel="icon"')
        self.assertContains(self.respuesta, "img/favicon.svg")
        self.assertNotContains(self.respuesta, "paginas/css/acerca_de.css")


class PruebasPaginaAcercaDe(SimpleTestCase):
    def setUp(self):
        self.respuesta = self.client.get(reverse("acerca_de"))

    def test_url_acerca_de(self):
        self.assertEqual(self.respuesta.status_code, 200)
        self.assertEqual(reverse("acerca_de"), "/acerca-de/")

    def test_plantilla_acerca_de(self):
        self.assertTemplateUsed(self.respuesta, "acerca_de.html")
        self.assertContains(self.respuesta, "<h1>Acerca de</h1>", html=True)

    def test_url_resuelve_vista_acerca_de(self):
        vista = resolve("/acerca-de/")
        self.assertEqual(vista.func.view_class, VistaAcercaDe)

    def test_archivos_estaticos(self):
        self.assertContains(self.respuesta, "css/base.css")
        self.assertContains(self.respuesta, "js/base.js")
        self.assertContains(self.respuesta, "paginas/css/acerca_de.css")
        self.assertContains(self.respuesta, "img/logo.svg", count=2)
