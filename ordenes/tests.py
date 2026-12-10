import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.http import urlencode

from libros.models import Libro

from .models import Orden

SECRETO_DE_PRUEBA = "whsec_prueba"


def firmar(cuerpo, secreto=SECRETO_DE_PRUEBA):
    marca = int(time.time())
    firma = hmac.new(
        secreto.encode(), f"{marca}.{cuerpo}".encode(), hashlib.sha256
    ).hexdigest()
    return f"t={marca},v1={firma}"


@override_settings(
    STRIPE_SECRET_KEY="sk_test_prueba", STRIPE_WEBHOOK_SECRET=SECRETO_DE_PRUEBA
)
class PruebasOrdenes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lectora = get_user_model().objects.create_user(
            username="lectora", email="lectora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Aura", autor="Carlos Fuentes", precio="159.00"
        )
        cls.url = reverse("comprar_libro", args=[cls.libro.pk])

    def test_comprar_requiere_sesion(self):
        respuesta = self.client.post(self.url)
        url_login = f"{reverse('account_login')}?{urlencode({'next': self.url})}"
        self.assertRedirects(respuesta, url_login)
        self.assertFalse(Orden.objects.exists())

    def test_comprar_por_get_no_permitido(self):
        self.client.force_login(self.lectora)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    @patch("ordenes.views.cliente_stripe")
    def test_comprar_crea_orden_y_redirige_a_stripe(self, cliente_stripe):
        crear = cliente_stripe.return_value.v1.checkout.sessions.create
        crear.return_value = SimpleNamespace(
            id="cs_test_123", url="https://checkout.stripe.com/c/pay/cs_test_123"
        )
        self.client.force_login(self.lectora)
        respuesta = self.client.post(self.url)
        self.assertRedirects(
            respuesta,
            "https://checkout.stripe.com/c/pay/cs_test_123",
            fetch_redirect_response=False,
        )
        orden = Orden.objects.get()
        self.assertEqual(orden.estado, Orden.Estado.PENDIENTE)
        self.assertEqual(orden.sesion_stripe, "cs_test_123")
        parametros = crear.call_args.kwargs["params"]
        self.assertEqual(
            parametros["line_items"][0]["price_data"]["unit_amount"], 15900
        )
        self.assertEqual(parametros["client_reference_id"], str(orden.id))

    @patch("ordenes.views.cliente_stripe")
    def test_el_precio_sale_de_la_base_de_datos(self, cliente_stripe):
        crear = cliente_stripe.return_value.v1.checkout.sessions.create
        crear.return_value = SimpleNamespace(id="cs_test_1", url="https://stripe")
        self.client.force_login(self.lectora)
        self.client.post(self.url, {"precio": "1.00"})
        self.assertEqual(str(Orden.objects.get().precio), "159.00")
        parametros = crear.call_args.kwargs["params"]
        self.assertEqual(
            parametros["line_items"][0]["price_data"]["unit_amount"], 15900
        )

    def test_no_se_puede_borrar_un_libro_vendido(self):
        self.crear_orden()
        with self.assertRaises(ProtectedError):
            self.libro.delete()

    def crear_orden(self, estado=Orden.Estado.PENDIENTE):
        return Orden.objects.create(
            comprador=self.lectora,
            libro=self.libro,
            precio="159.00",
            sesion_stripe="cs_test_123",
            estado=estado,
        )

    def enviar_evento(self, cuerpo, firma):
        return self.client.post(
            reverse("webhook_stripe"),
            cuerpo,
            content_type="application/json",
            headers={"Stripe-Signature": firma},
        )

    def evento_pagado(self, estado_pago="paid"):
        return json.dumps(
            {
                "id": "evt_prueba",
                "object": "event",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "object": "checkout.session",
                        "id": "cs_test_123",
                        "payment_status": estado_pago,
                    }
                },
            }
        )

    def test_webhook_marca_la_orden_como_pagada(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado()
        respuesta = self.enviar_evento(cuerpo, firmar(cuerpo))
        self.assertEqual(respuesta.status_code, 200)
        orden.refresh_from_db()
        self.assertEqual(orden.estado, Orden.Estado.PAGADA)
        self.assertIsNotNone(orden.fecha_pago)

    def test_webhook_rechaza_firma_falsa(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado()
        respuesta = self.enviar_evento(cuerpo, firmar(cuerpo, "whsec_otro"))
        self.assertEqual(respuesta.status_code, 400)
        orden.refresh_from_db()
        self.assertEqual(orden.estado, Orden.Estado.PENDIENTE)
        self.assertEqual(len(mail.outbox), 0)

    def test_webhook_sin_pago_no_marca_la_orden(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado(estado_pago="unpaid")
        self.enviar_evento(cuerpo, firmar(cuerpo))
        orden.refresh_from_db()
        self.assertEqual(orden.estado, Orden.Estado.PENDIENTE)

    def test_webhook_repetido_no_cambia_la_fecha(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo))
        orden.refresh_from_db()
        primera_fecha = orden.fecha_pago
        self.enviar_evento(cuerpo, firmar(cuerpo))
        orden.refresh_from_db()
        self.assertEqual(orden.fecha_pago, primera_fecha)

    # Reto: correo de confirmación
    def test_webhook_envia_correo_de_confirmacion(self):
        self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo))
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["lectora@ejemplo.mx"])
        self.assertEqual(correo.subject, "[Librería] Confirmación de tu compra")
        self.assertIn("Aura", correo.body)
        self.assertIn("$159.00", correo.body)
        html, tipo = correo.alternatives[0]
        self.assertEqual(tipo, "text/html")
        self.assertIn("¡Gracias por tu compra!", html)

    def test_evento_repetido_no_envia_otro_correo(self):
        self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo))
        self.enviar_evento(cuerpo, firmar(cuerpo))
        self.assertEqual(len(mail.outbox), 1)

    def test_mis_compras_solo_muestra_las_propias(self):
        self.crear_orden()
        otro = get_user_model().objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        self.client.force_login(otro)
        respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Todavía no has comprado ningún libro.")
        self.client.force_login(self.lectora)
        respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Aura")

    def test_pagina_de_exito_solo_con_la_orden_propia(self):
        self.crear_orden(estado=Orden.Estado.PAGADA)
        url = f"{reverse('orden_exito')}?session_id=cs_test_123"
        self.client.force_login(self.lectora)
        self.assertContains(self.client.get(url), "Recibimos tu pago")
        otro = get_user_model().objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        self.client.force_login(otro)
        self.assertNotContains(self.client.get(url), "Recibimos tu pago")

    # Reto: "Ya lo compraste"
    def test_detalle_muestra_ya_lo_compraste(self):
        self.crear_orden(estado=Orden.Estado.PAGADA)
        self.client.force_login(self.lectora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, "Ya lo compraste")
        self.assertNotContains(respuesta, self.url)

    def test_orden_pendiente_sigue_mostrando_comprar(self):
        self.crear_orden()
        self.client.force_login(self.lectora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, "Ya lo compraste")
        self.assertContains(respuesta, self.url)


class PruebasRendimientoOrdenes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lector = get_user_model().objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        for n in range(3):
            libro = Libro.objects.create(
                titulo=f"Libro {n}", autor="Autora", precio="100.00"
            )
            Orden.objects.create(comprador=cls.lector, libro=libro, precio="100.00")

    def test_mis_compras_con_consultas_fijas(self):
        self.client.force_login(self.lector)
        # sesión, usuario y órdenes con su libro (select_related)
        with self.assertNumQueries(3):
            respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Libro 2")


class PruebasEliminarLibroVendido(TestCase):
    """Reto 4.10, hueco 2: eliminar un libro con órdenes daba un error 500."""

    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.empleada = Usuario.objects.create_user(
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.empleada.user_permissions.add(
            Permission.objects.get(codename="delete_libro")
        )
        cls.lector = Usuario.objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        Orden.objects.create(comprador=cls.lector, libro=cls.libro, precio="159.00")

    def test_muestra_mensaje_en_lugar_de_error(self):
        self.client.force_login(self.empleada)
        respuesta = self.client.post(
            reverse("eliminar_libro", args=[self.libro.pk]), follow=True
        )
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.assertContains(respuesta, "No se puede eliminar un libro que ya tiene órdenes")
        self.assertTrue(Libro.objects.filter(pk=self.libro.pk).exists())

    def test_libro_sin_ordenes_si_se_elimina(self):
        libro = Libro.objects.create(titulo="Balún Canán", autor="Rosario Castellanos", precio="199.00")
        self.client.force_login(self.empleada)
        respuesta = self.client.post(reverse("eliminar_libro", args=[libro.pk]))
        self.assertRedirects(respuesta, reverse("lista_libros"))
        self.assertFalse(Libro.objects.filter(pk=libro.pk).exists())
