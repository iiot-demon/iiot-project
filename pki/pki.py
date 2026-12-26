#!/usr/bin/env python3
"""Offline lab CA and per-workload certificate bundles. Requires OpenSSL 3."""
import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import tempfile

# CN is an authenticated Mosquitto ACL identity, never an MQTT client-supplied name.
# (host bundle, issuer, EKU, DNS/IP SANs)
ROLES = {
    "gateway-broker": ("gateway", "mqtt", "serverAuth", ["broker", "172.30.88.1", "127.0.0.1"]),
    "gateway-health": ("gateway", "mqtt", "clientAuth", []),
    "gateway-collector": ("gateway", "mqtt", "clientAuth", []),
    "gateway-forwarder-source": ("gateway", "mqtt", "clientAuth", []),
    "gateway-forwarder-target": ("gateway", "mqtt", "clientAuth", []),
    "gateway-modbus": ("gateway", "modbus", "clientAuth", []),
    "cloud-broker": ("cloud", "mqtt", "serverAuth", ["cloud-broker", "172.30.99.2", "127.0.0.1"]),
    "cloud-health": ("cloud", "mqtt", "clientAuth", []),
    "cloud-analytics": ("cloud", "mqtt", "clientAuth", []),
    "cloud-nodered": ("cloud", "mqtt", "clientAuth", []),
    "cloud-web": ("cloud", "web", "serverAuth", ["localhost", "127.0.0.1"]),
    "operator": ("operator", "web", "clientAuth", []),
    "simulation-operator": ("operator", "simulation", "clientAuth", []),
    "process-controller": ("infra", "modbus", "clientAuth", []),
    "plant-http": ("infra", "simulation", "clientAuth", []),
    "management-http": ("infra", "simulation", "serverAuth,clientAuth", ["localhost", "127.0.0.1", "management"]),
}
for name, suffix in (("temperature",20),("level",21),("heater",30),("valve",31)):
    ROLES[name+"-modbus"] = ("infra","modbus","serverAuth",[name, f"172.30.88.{suffix}"])
    ROLES[name+"-http"] = ("infra","simulation","serverAuth",[name+"-mgmt",name,f"172.30.89.{suffix}"])
for name, suffix in (("camera",50),("environment",51),("energy",52)):
    ROLES[name+"-mqtt"] = ("infra","mqtt","clientAuth",[])
    ROLES[name+"-http"] = ("infra","simulation","serverAuth,clientAuth",[name+"-mgmt",name,f"172.30.89.{suffix}"])
ISSUERS = sorted({role[1] for role in ROLES.values()})


def run(*args, password=None):
    return subprocess.run(["openssl", *map(str,args)], check=True,
                          input=None if password is None else password+"\n",
                          text=True, stdout=subprocess.PIPE).stdout


def write(path, content, mode=0o600):
    path.write_text(content)
    path.chmod(mode)


def new_dir(path):
    path.mkdir(mode=0o700, parents=False, exist_ok=False)
    return path


def serial():
    # 159-bit positive random certificate serial per invocation.
    return "0x" + secrets.token_hex(19)


def sans(values):
    def item(value):
        try:
            ipaddress.ip_address(value)
            return "IP:" + value
        except ValueError:
            return "DNS:" + value
    return ",".join(map(item, values))


def init_ca(authority, password):
    root = new_dir(authority / "root")
    run("genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:prime256v1",
        "-aes-256-cbc","-pass","stdin","-out",root/"key.pem",password=password)
    run("req","-new","-x509","-sha256","-days","3650","-set_serial",serial(),
        "-key",root/"key.pem","-passin","stdin","-subj","/CN=IIoT Lab Offline Root",
        "-addext","basicConstraints=critical,CA:TRUE,pathlen:1",
        "-addext","keyUsage=critical,keyCertSign,cRLSign",
        "-out",root/"cert.pem",password=password)
    for name in ISSUERS:
        issuer = new_dir(authority / name)
        run("genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:prime256v1",
            "-aes-256-cbc","-pass","stdin","-out",issuer/"key.pem",password=password)
        run("req","-new","-key",issuer/"key.pem","-passin","stdin","-subj",f"/CN=IIoT {name} Issuing CA",
            "-out",issuer/"request.csr",password=password)
        ext=issuer/"extensions.cnf"
        write(ext,"basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n")
        run("x509","-req","-in",issuer/"request.csr","-CA",root/"cert.pem","-CAkey",root/"key.pem",
            "-passin","stdin","-set_serial",serial(),"-days","1825","-sha256","-extfile",ext,"-out",issuer/"cert.pem",password=password)
        (issuer/"request.csr").unlink(); ext.unlink()
    return root


def issue(authority, deployment, password, days):
    root=authority/"root"/"cert.pem"
    for host in sorted({v[0] for v in ROLES.values()}):
        new_dir(deployment/host)
    for name,(host,issuer,eku,addresses) in ROLES.items():
        dest=new_dir(deployment/host/name)
        ca=authority/issuer
        # The protected export directories are 0700. Files individually mounted
        # read-only into a single workload need to be readable by its container UID.
        write(dest/"ca.pem",root.read_text(),0o444)
        write(dest/"peer-ca.pem",(ca/"cert.pem").read_text(),0o444)
        with tempfile.TemporaryDirectory(dir=dest) as work:
            work=Path(work)
            run("genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:prime256v1","-out",dest/"key.pem")
            run("req","-new","-key",dest/"key.pem","-subj",f"/CN={name}","-out",work/"req.pem")
            conf="basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage="+eku+"\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n"
            if addresses: conf+="subjectAltName="+sans(addresses)+"\n"
            write(work/"ext",conf)
            run("x509","-req","-in",work/"req.pem","-CA",ca/"cert.pem","-CAkey",ca/"key.pem",
                "-passin","stdin","-set_serial",serial(),"-days",days,"-sha256","-extfile",work/"ext",
                "-out",work/"leaf.pem",password=password)
            write(dest/"cert.pem",(work/"leaf.pem").read_text()+(ca/"cert.pem").read_text(),0o444)
        (dest/"key.pem").chmod(0o444)
    # The simulation's existing application-level control token remains required.
    token=secrets.token_urlsafe(32)
    write(deployment/"infra"/"simulation-token", token+"\n",0o444)
    write(deployment/"operator"/"simulation-token", token+"\n",0o400)
    verify(deployment)


def verify(deployment):
    for name,(host,issuer,eku,addresses) in ROLES.items():
        dest=deployment/host/name
        for directory in (deployment, deployment/host, dest):
            if directory.is_symlink() or stat.S_IMODE(directory.stat().st_mode)&0o077:
                raise ValueError(f"Unprotected directory: {directory}")
        for f in ("ca.pem","peer-ca.pem","key.pem","cert.pem"):
            if not (dest/f).is_file() or (dest/f).is_symlink():
                raise ValueError(f"Missing regular file: {dest/f}")
        if run("pkey","-in",dest/"key.pem","-pubout") != run("x509","-in",dest/"cert.pem","-pubkey","-noout"):
            raise ValueError(f"Key mismatch: {name}")
        for purpose in ("sslserver","sslclient"):
            if (purpose=="sslserver" and "serverAuth" in eku) or (purpose=="sslclient" and "clientAuth" in eku):
                run("verify","-CAfile",dest/"ca.pem","-untrusted",dest/"peer-ca.pem","-purpose",purpose,dest/"cert.pem")
        run("x509","-in",dest/"cert.pem","-noout","-checkend","86400")
        for value in addresses:
            try: ipaddress.ip_address(value); flag="-checkip"
            except ValueError: flag="-checkhost"
            if "does match" not in run("x509","-in",dest/"cert.pem","-noout",flag,value):
                raise ValueError(f"SAN mismatch: {name}: {value}")
    print(f"Verified {len(ROLES)} workload identities; no secrets printed.")


def passphrase(args):
    if args.passphrase_file:
        p=Path(args.passphrase_file)
        if p.is_symlink() or stat.S_IMODE(p.stat().st_mode)&0o077:
            raise ValueError("Passphrase file must be private (0600 or stricter)")
        value=p.read_text().rstrip("\n")
    else:
        value=getpass.getpass("Offline CA passphrase: ")
        if args.action=="init" and value!=getpass.getpass("Repeat CA passphrase: "):
            raise ValueError("Passphrases do not match")
    if len(value)<12 or "\n" in value or "\r" in value:
        raise ValueError("Use a single-line CA passphrase of at least 12 characters")
    return value


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["init","issue","verify"])
    parser.add_argument("--out",required=True,type=Path,help="New private CA directory (init), new export directory (issue), or export directory (verify)")
    parser.add_argument("--ca",type=Path,help="Existing authority directory for issue")
    parser.add_argument("--days",type=int,default=90)
    parser.add_argument("--passphrase-file",help="Private file, for automated offline provisioning/tests only")
    args=parser.parse_args()
    os.umask(0o077)
    out=args.out.expanduser().resolve()
    # Absolutely no PKI state created inside this Git checkout.
    for p in (out,args.ca.expanduser().resolve() if args.ca else None):
        if p is not None and any((x/".git").exists() for x in (p,*p.parents)):
            raise ValueError("PKI state must live outside Git checkouts")
    if args.action=="verify":
        verify(out); return
    if not 2<=args.days<=365:
        raise ValueError("Leaf validity must be 2..365 days")
    password=passphrase(args)
    out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if args.action=="init":
        new_dir(out)
        auth=new_dir(out/"authority")
        init_ca(auth,password)
        issue(auth,new_dir(out/"deploy"),password,args.days)
    else:
        if not args.ca: parser.error("--ca is required for issue")
        issue(args.ca.expanduser().resolve(),new_dir(out),password,args.days)
    print("Keep authority offline; distribute ONLY the respective deploy host directories.")


if __name__=="__main__":
    main()
