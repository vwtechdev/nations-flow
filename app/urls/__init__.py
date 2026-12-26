from . import (accounts, api, cash_registers, categories, churches, dashboard, exports, fields,
               health, notifications, pwa, shepherds, transactions)

urlpatterns = [
    *dashboard.urlpatterns,
    *accounts.urlpatterns,
    *transactions.urlpatterns,
    *api.urlpatterns,
    *exports.urlpatterns,
    *cash_registers.urlpatterns,
    *categories.urlpatterns,
    *churches.urlpatterns,
    *fields.urlpatterns,
    *shepherds.urlpatterns,
    *notifications.urlpatterns,
    *health.urlpatterns,
    *pwa.urlpatterns,
]
