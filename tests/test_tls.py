import socket
import ssl
from urllib.error import URLError
from urllib.request import HTTPSHandler
import pytest
from autointel import buyer as b
from autointel.tls import verified_context


def test_context_has_roots_and_does_not_disable_verification():
    context=verified_context()
    assert context.cert_store_stats()['x509_ca']>0
    assert context.check_hostname is True and context.verify_mode==ssl.CERT_REQUIRED


@pytest.mark.parametrize('cause,message',[(ssl.SSLCertVerificationError(1,'fixture'),'certificate validation'),(socket.gaierror(-2,'fixture'),'hostname could not be resolved'),(TimeoutError('fixture'),'timed out')])
def test_provider_network_errors_are_actionable_and_safe(monkeypatch,cause,message):
    class Opener:
        def open(self,*a,**k):raise URLError(cause)
    def build(*handlers):
        h=next(x for x in handlers if isinstance(x,HTTPSHandler))
        assert h._context.check_hostname and h._context.verify_mode==ssl.CERT_REQUIRED
        return Opener()
    monkeypatch.setattr(b,'build_opener',build)
    with pytest.raises(b.BuyerError,match=message):b.fetch_json(b.GEMINI_URL,key='fixture-test-not-real')
