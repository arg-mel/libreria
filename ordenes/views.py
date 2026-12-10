import stripe
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.mail import send_mail
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.generic import ListView, TemplateView

from libros.models import Libro

from .models import Orden


def cliente_stripe():
    return stripe.StripeClient(settings.STRIPE_SECRET_KEY)


class VistaComprarLibro(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        libro = get_object_or_404(Libro, pk=pk)
        orden = Orden.objects.create(
            comprador=request.user, libro=libro, precio=libro.precio
        )
        url_exito = request.build_absolute_uri(reverse("orden_exito"))
        sesion = cliente_stripe().v1.checkout.sessions.create(
            params={
                "mode": "payment",
                "line_items": [
                    {
                        "price_data": {
                            "currency": "mxn",
                            "unit_amount": int(orden.precio * 100),
                            "product_data": {"name": libro.titulo},
                        },
                        "quantity": 1,
                    }
                ],
                "customer_email": request.user.email,
                "client_reference_id": str(orden.id),
                "success_url": url_exito + "?session_id={CHECKOUT_SESSION_ID}",
                "cancel_url": request.build_absolute_uri(libro.get_absolute_url()),
            }
        )
        orden.sesion_stripe = sesion.id
        orden.save()
        return redirect(sesion.url)


def enviar_confirmacion(orden):
    """Correo al comprador cuando su orden queda pagada."""
    contexto = {"orden": orden}
    send_mail(
        f"{settings.ACCOUNT_EMAIL_SUBJECT_PREFIX}Confirmación de tu compra",
        render_to_string("ordenes/email/confirmacion.txt", contexto),
        None,
        [orden.comprador.email],
        html_message=render_to_string("ordenes/email/confirmacion.html", contexto),
    )


@csrf_exempt
@require_POST
def webhook_stripe(request):
    try:
        evento = cliente_stripe().construct_event(
            request.body,
            request.headers.get("Stripe-Signature"),
            settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponseBadRequest()

    if evento.type == "checkout.session.completed":
        sesion = evento.data.object
        if sesion.payment_status == "paid":
            actualizadas = Orden.objects.filter(
                sesion_stripe=sesion.id, estado=Orden.Estado.PENDIENTE
            ).update(estado=Orden.Estado.PAGADA, fecha_pago=timezone.now())
            # Si Stripe repite el evento, la orden ya no está pendiente,
            # actualizadas vale 0 y el correo no se envía otra vez.
            if actualizadas:
                for orden in Orden.objects.filter(sesion_stripe=sesion.id):
                    enviar_confirmacion(orden)
    return HttpResponse()


class VistaOrdenExito(LoginRequiredMixin, TemplateView):
    template_name = "ordenes/exito.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["orden"] = Orden.objects.filter(
            comprador=self.request.user,
            sesion_stripe=self.request.GET.get("session_id", ""),
        ).first()
        return context


class VistaMisOrdenes(LoginRequiredMixin, ListView):
    template_name = "ordenes/mis_ordenes.html"
    context_object_name = "ordenes"

    def get_queryset(self):
        return Orden.objects.filter(comprador=self.request.user).select_related(
            "libro"
        )
