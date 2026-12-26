"""Integration tests for real broker and Modbus server on an isolated CI runner."""
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
import time
from unittest.mock import patch

import paho.mqtt.client as mqtt

ROOT=Path(__file__).resolve().parents[1]
DEPLOY=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(ROOT/"iiot-lab-devices/simulation"))
from modbus_tls import modbus_client
from transport_tls import client_context

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]

def wait_port(port,process):
    for _ in range(100):
        if process.poll() is not None: raise RuntimeError(f"Child exited: {process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1",port),.1): return
        except OSError: time.sleep(.1)
    raise RuntimeError(f"Listener timeout: {port}")

def stop(process):
    process.terminate()
    try: process.wait(5)
    except subprocess.TimeoutExpired: process.kill();process.wait()

def modbus():
    port,http=free_port(),free_port()
    env={**os.environ,"IIOT_TLS_REQUIRED":"1","MODBUS_TLS_DIR":str(DEPLOY/"infra/temperature-modbus"),
         "SIM_TLS_DIR":str(DEPLOY/"infra/temperature-http"),"SIM_TOKEN_FILE":str(DEPLOY/"infra/simulation-token"),
         "SIM_HTTP_BIND":"127.0.0.1","MODBUS_BIND":"127.0.0.1"}
    p=subprocess.Popen([sys.executable,str(ROOT/"iiot-lab-devices/simulation/device.py"),
                         "--kind","sensor","--name","temperature","--initial","20",
                         "--modbus-port",str(port),"--http-port",str(http)],env=env)
    try:
        wait_port(port,p)
        # Resolve the fixture's DNS name locally without editing host DNS.
        original=socket.getaddrinfo
        def resolve(host,*args,**kw):
            return original("127.0.0.1" if host=="temperature" else host,*args,**kw)
        with patch("socket.getaddrinfo",side_effect=resolve),patch.dict(os.environ,{"IIOT_TLS_REQUIRED":"1","MODBUS_TLS_DIR":str(DEPLOY/"infra/process-controller")}):
            c=modbus_client("temperature",port=port,timeout=2)
            try:
                assert c.connect(),"authenticated Modbus connect failed"
                result=c.read_input_registers(address=0,count=1,device_id=1)
                assert not result.isError() and result.registers[0]==2000,result
            finally:c.close()
            c=modbus_client("localhost",port=port,timeout=2)
            try: assert not c.connect(),"wrong hostname was accepted"
            finally:c.close()
        # Verify the device management HTTPS API's actual response with mTLS.
        from urllib.request import urlopen
        with patch("socket.getaddrinfo",side_effect=resolve):
            with urlopen(f"https://temperature:{http}/health", context=client_context(DEPLOY/"infra/plant-http"),timeout=3) as response:
                assert response.status==200
        print("PASS real Modbus TLS request, hostname rejection, and HTTPS mTLS")
    finally: stop(p)

def broker():
    port=free_port()
    name="iiot-pki-mqtt-test-"+str(os.getpid())
    repo=ROOT/"iiot-lab-gateway"
    certs=DEPLOY/"gateway/gateway-broker"
    mounts={repo/"mosquitto/secure.conf":"/mosquitto/config/mosquitto.conf",
            repo/"mosquitto/secure.acl":"/mosquitto/config/secure.acl"}
    for f in ("ca.pem","cert.pem","key.pem"):
        mounts[certs/f]="/run/iiot-pki/broker/"+f
    argv=["docker","run","--rm","--name",name,"-p",f"127.0.0.1:{port}:1883"]
    for src,dst in mounts.items():
        argv.extend(["--mount",f"type=bind,src={src},dst={dst},readonly"])
    p=subprocess.Popen(argv+["eclipse-mosquitto:2.0"])
    try:
        wait_port(port,p)
        # Docker's port proxy may accept TCP before the broker has loaded its
        # certificate and listener. Require an authenticated TLS handshake.
        ready_ctx=client_context(DEPLOY/"infra/camera-mqtt")
        for attempt in range(50):
            try:
                with socket.create_connection(("127.0.0.1",port),timeout=1) as raw:
                    with ready_ctx.wrap_socket(raw,server_hostname="127.0.0.1"):
                        break
            except (OSError,ssl.SSLError):
                if p.poll() is not None or attempt==49: raise
                time.sleep(.2)
        def publish(role,topic):
            connected=threading.Event();ack=threading.Event();result={}
            c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,protocol=mqtt.MQTTv5)
            c.tls_set_context(client_context(DEPLOY/role))
            def on_connect(client,userdata,flags,reason,properties):
                result["connect"]=reason;connected.set()
            def on_publish(client,userdata,mid,reason,properties):
                result["publish"]=reason;ack.set()
            c.on_connect=on_connect;c.on_publish=on_publish
            c.connect("127.0.0.1",port,5);c.loop_start()
            try:
                assert connected.wait(5) and not result["connect"].is_failure,result
                c.publish(topic,"test",qos=1)
                assert ack.wait(5),result
                return result["publish"].is_failure
            finally: c.disconnect();c.loop_stop()
        assert not publish("infra/camera-mqtt","factory/ot/camera/camera-01")
        assert publish("infra/camera-mqtt","factory/ot/heater"),"unauthorized publication accepted"
        print("PASS real Mosquitto mTLS and per-CN topic ACL")
    finally:
        subprocess.run(["docker","logs",name],check=False)
        subprocess.run(["docker","rm","-f",name],check=False)
        stop(p)

modbus()
broker()
