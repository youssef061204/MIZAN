from django.apps import AppConfig
from django.contrib.auth.signals import user_logged_in


def bind_workspace(sender, user, request, **kwargs):
    from .models import Member

    member = Member.objects.filter(user=user).first()
    request.session["workspace"] = member.binding if member else None


class AccountsConfig(AppConfig):
    name = "accounts"

    def ready(self):
        user_logged_in.connect(bind_workspace, dispatch_uid="mizan.workspace")
