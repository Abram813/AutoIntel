"""Build a verified HTTPS context even on Python installs without a CA store."""
import ssl


def verified_context():
    context=ssl.create_default_context()
    if context.cert_store_stats().get('x509_ca',0)==0:
        # python.org/macOS virtual environments may point at an absent CA file.
        # The standard certifi bundle supplies trusted roots, never disables
        # certificate validation or hostname verification.
        try:
            import certifi
            context.load_verify_locations(cafile=certifi.where())
        except (ImportError,OSError,ssl.SSLError) as exc:
            raise ssl.SSLError('No trusted CA bundle available; install AutoIntel runtime dependencies.') from exc
    return context
