from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from lacteos import views_publicas

admin.site.site_header = "Lácteos UPEC — Administración"
admin.site.site_title = "Lácteos UPEC"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="lacteos/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # GS1 Digital Link: lo que se codifica en el QR de cada producto
    path("01/<str:gtin>/10/<str:lote>", views_publicas.procedencia_gs1, name="procedencia_gs1"),
    path("01/<str:gtin>/10/<str:lote>/", views_publicas.procedencia_gs1),
    path("p/<str:codigo>/", views_publicas.procedencia, name="procedencia"),
    path("api/", include("lacteos.urls_api")),
    path("", include("lacteos.urls")),
]
