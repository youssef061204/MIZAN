from django.urls import include, path

from accounts import demo, views

urlpatterns = [
    path("login/", views.login, name="login"),
    path("logout/", views.logout, name="logout"),
    path("language/", views.language, name="language"),
    path("demo/", demo.start, name="demo"),
    path("demo/role/", demo.switch, name="demo_role"),
    path("health/", views.health, name="health"),
    path("", include("ledger.urls")),
]
