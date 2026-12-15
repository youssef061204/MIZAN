from django.urls import path
from . import views

urlpatterns = [
    path("", views.overview, name="home"),
    path("activity/", views.activity, name="activity"),
    path("guide/", views.guide, name="guide"),
    path("template.csv", views.template, name="template"),
    path("new/", views.create, name="create"),
    path("cases/<int:pk>/", views.detail, name="detail"),
    path("cases/<int:pk>/import/", views.upload, name="upload"),
    path("cases/<int:pk>/confirm/", views.confirm, name="confirm"),
    path("cases/<int:pk>/action/", views.action, name="action"),
    path("cases/<int:pk>/evidence/", views.evidence, name="evidence"),
    path("cases/<int:pk>/request/", views.packet, name="packet"),
]
