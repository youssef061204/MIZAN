from django.urls import include, path

from accounts import views

urlpatterns = [
    path("login/", views.login, name="login"),
    path("logout/", views.logout, name="logout"),
    path("language/", views.language, name="language"),
    path("health/", views.health, name="health"),
    path("", include("ledger.urls")),
]
