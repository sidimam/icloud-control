"""Wallet Orders per Wallet Shipment Bridge: pacchetti .order firmati e web service ufficiale Apple (PoC, fase 1).

Riferimenti (letti il 30/11/2026 da developer.apple.com/documentation/walletorders):
- Order, ShippingFulfillment, PickupFulfillment, Merchant, OrderProvider, LineItem: schema di order.json (schemaVersion 1)
- Building a distributable order package: manifest.json (SHA-256), firma PKCS #7 staccata, zip rinominato .order
- Web service: POST/DELETE /v1/devices/{d}/registrations/{otid}/{oid}, GET /v1/devices/{d}/registrations/{otid},
  GET /v1/orders/{otid}/{oid} (application/vnd.apple.finance.order), POST /v1/log; Authorization «AppleOrder <token>»
- Push: topic = Order Type ID, payload vuoto
Solo libreria standard di Python (3.9+) e il comando openssl.
"""
__version__ = "0.1.0"
MIME_ORDER = "application/vnd.apple.finance.order"
