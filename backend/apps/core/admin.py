from django.contrib import admin
from .models import AuditLog, Notification, Office, Role, SystemPermission, SystemSetting, User, UserRole

admin.site.register(Office)
admin.site.register(SystemPermission)
admin.site.register(Role)
admin.site.register(User)
admin.site.register(UserRole)
admin.site.register(SystemSetting)
admin.site.register(Notification)
admin.site.register(AuditLog)
