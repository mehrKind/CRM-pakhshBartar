from contextvars import ContextVar
from django.db.models.signals import pre_save, post_save, post_delete
from django.dispatch import receiver
from .models import AuditEvent

current_request = ContextVar('audit_request', default=None)
EXCLUDED = {'password', 'token_version', 'last_login', 'token_digest'}
APPS = {'accounts','customers','activities','sales','purchases','notifications','system_settings'}

def watched(sender):
    return sender._meta.app_label in APPS and sender._meta.model_name not in {'auditevent','notificationread','passwordresetchallenge'}

def snapshot(instance):
    return {f.name: getattr(instance, f.attname) for f in instance._meta.concrete_fields if f.name not in EXCLUDED and not f.name.endswith('image') and f.get_internal_type() not in {'FileField','ImageField'}}

def record(action, resource, object_id, before=None, after=None):
    request = current_request.get()
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        AuditEvent.objects.create(actor=user,actor_name=str(user),action=action,resource=resource,object_id=str(object_id),before=before or {},after=after or {})

@receiver(pre_save)
def before_save(sender, instance, raw=False, **kwargs):
    if raw or not watched(sender) or current_request.get() is None: return
    old = sender.objects.filter(pk=instance.pk).first() if instance.pk else None
    instance._audit_before = snapshot(old) if old else {}

@receiver(post_save)
def after_save(sender, instance, created=False, raw=False, **kwargs):
    if raw or not watched(sender) or current_request.get() is None: return
    before = getattr(instance, '_audit_before', {})
    after = snapshot(instance)
    if before != after: record('CREATE' if created else 'UPDATE',sender._meta.label,instance.pk,before,after)

@receiver(post_delete)
def after_delete(sender, instance, **kwargs):
    if watched(sender): record('DELETE',sender._meta.label,instance.pk,snapshot(instance),{})

class AuditMiddleware:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        token = current_request.set(request)
        try: return self.get_response(request)
        finally: current_request.reset(token)
