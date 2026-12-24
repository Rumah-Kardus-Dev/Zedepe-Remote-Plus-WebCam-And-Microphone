import datetime as dt
import os, ssl, subprocess
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PEM = serialization.Encoding.PEM


def valid(path, domain):
    try:
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        soon = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=7)
        return domain in names.get_values_for_type(x509.DNSName) and cert.not_valid_after_utc > soon
    except (OSError, ValueError, x509.ExtensionNotFound):
        return False


def create(folder, domain):
    folder.mkdir(exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Zedepe Remote ({domain})")])

    def base(subject, public):
        return (x509.CertificateBuilder().subject_name(subject).issuer_name(ca_name).public_key(public)
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=820)))

    ca = (base(ca_name, ca_key.public_key())
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
          .add_extension(x509.NameConstraints([x509.DNSName(domain)], None), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False)
          .sign(ca_key, hashes.SHA256()))
    server = (base(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domain)]), key.public_key())
              .add_extension(x509.SubjectAlternativeName([x509.DNSName(domain)]), False)
              .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
              .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
              .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
              .sign(ca_key, hashes.SHA256()))

    key_path = folder / "server.key"
    key_path.unlink(missing_ok=True)
    key_path.touch()
    if os.name == "nt":
        subprocess.run(["icacls", str(key_path), "/inheritance:r", "/grant:r", "*S-1-5-18:F", "*S-1-5-32-544:F"],
                       check=True, capture_output=True, creationflags=0x08000000)
    key_path.write_bytes(key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (folder / "server.crt").write_bytes(server.public_bytes(PEM))
    (folder / "ca.crt").write_bytes(ca.public_bytes(PEM))


def context(folder, domain):
    ready = (folder / "server.key").exists() and (folder / "ca.crt").exists()
    if not (ready and valid(folder / "server.crt", domain)):
        create(folder, domain)
    tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls.load_cert_chain(folder / "server.crt", folder / "server.key")
    return tls
