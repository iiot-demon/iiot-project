"""Loopback-only certificate trust, hostname and client-auth regression tests."""
import argparse
import pathlib
import socket
import ssl
import threading
import unittest

DEPLOY=None

def client(role, host, with_cert=True):
    p=DEPLOY/role
    ctx=ssl.create_default_context(cafile=str(p/"ca.pem"))
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    if with_cert: ctx.load_cert_chain(p/"cert.pem",p/"key.pem")
    return ctx

def exchange(server_role, client_role, identity, with_cert=True):
    p=DEPLOY/server_role
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(p/"cert.pem",p/"key.pem")
    ctx.load_verify_locations(cafile=str(p/"peer-ca.pem"))
    ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.verify_mode=ssl.CERT_REQUIRED
    result=[]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0)); listener.listen(); listener.settimeout(3)
        def serve():
            try:
                raw,_=listener.accept()
                with raw:
                    raw.settimeout(3)
                    with ctx.wrap_socket(raw,server_side=True) as secure:
                        if secure.recv(1)==b"x": secure.sendall(b"y"); result.append(True)
            except (OSError,ValueError): result.append(False)
        t=threading.Thread(target=serve);t.start()
        success=False
        try:
            with socket.create_connection(listener.getsockname(),timeout=3) as sock:
                with client(client_role,identity,with_cert).wrap_socket(sock,server_hostname=identity) as conn:
                    conn.sendall(b"x");success=conn.recv(1)==b"y"
        except (OSError,ValueError): pass
        t.join(5)
        return success and result==[True]

class TLS(unittest.TestCase):
    def test_modbus_accepts_controller_and_collector(self):
        for role in ("infra/process-controller","gateway/gateway-modbus"):
            self.assertTrue(exchange("infra/temperature-modbus",role,"temperature"))
    def test_modbus_rejects_mqtt_certificate(self):
        self.assertFalse(exchange("infra/temperature-modbus","infra/camera-mqtt","temperature"))
    def test_rejects_missing_client_cert(self):
        self.assertFalse(exchange("gateway/gateway-broker","infra/camera-mqtt","broker",False))
    def test_rejects_wrong_server_identity(self):
        self.assertFalse(exchange("gateway/gateway-broker","infra/camera-mqtt","wrong-name"))
    def test_mqtt_client_trust(self):
        self.assertTrue(exchange("gateway/gateway-broker","infra/camera-mqtt","172.30.88.1"))
    def test_http_client_trust(self):
        self.assertTrue(exchange("infra/management-http","operator/simulation-operator","localhost"))
        self.assertFalse(exchange("infra/management-http","operator/operator","localhost"))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("deploy",type=pathlib.Path)
    DEPLOY=p.parse_args().deploy
    unittest.main(argv=[__file__],verbosity=2)
