"""Проверка электронной подписи: CMS/PKCS#7, сертификат, контрольная сумма."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone as dt_timezone

from asn1crypto import cms, x509 as asn1x509
from cryptography import x509 as crypto_x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa


class SignatureError(Exception):
    """Подпись не прошла проверку."""


GOST_OIDS = {
    "1.2.643.7.1.1.3.2",  # ГОСТ Р 34.10-2012, 256
    "1.2.643.7.1.1.3.3",  # ГОСТ Р 34.10-2012, 512
    "1.2.643.2.2.19",     # ГОСТ Р 34.10-2001
}

HASHES = {
    "sha1": hashes.SHA1,
    "sha256": hashes.SHA256,
    "sha384": hashes.SHA384,
    "sha512": hashes.SHA512,
}


def _name(certificate: asn1x509.Certificate) -> str:
    try:
        return certificate.subject.human_friendly
    except Exception:  # pragma: no cover
        return str(certificate.subject)


def verify_cms(data: bytes, document: bytes) -> dict:
    """Разобрать CMS-подпись, проверить сертификат и контрольную сумму документа."""
    try:
        content_info = cms.ContentInfo.load(data)
    except Exception as exc:
        raise SignatureError("Файл не является CMS/PKCS#7 подписью.") from exc

    if content_info["content_type"].native != "signed_data":
        raise SignatureError("В файле нет подписанных данных (SignedData).")

    signed_data = content_info["content"]
    if "certificates" not in signed_data:
        raise SignatureError("В подписи нет сертификата подписанта.")

    certificates = [item.chosen for item in signed_data["certificates"]]
    if not certificates:
        raise SignatureError("В подписи нет сертификата подписанта.")

    signer = signed_data["signer_infos"][0]
    certificate = None
    for candidate in certificates:
        if (
            candidate.serial_number == signer["sid"].chosen["serial_number"].native
            and candidate.issuer == signer["sid"].chosen["issuer"]
        ):
            certificate = candidate
            break
    if certificate is None:
        certificate = certificates[0]

    not_before = certificate["tbs_certificate"]["validity"]["not_before"].native
    not_after = certificate["tbs_certificate"]["validity"]["not_after"].native
    now = datetime.now(dt_timezone.utc)
    if not (not_before <= now <= not_after):
        raise SignatureError(
            f"Сертификат недействителен: срок {not_before:%d.%m.%Y}–{not_after:%d.%m.%Y}."
        )

    algorithm = signer["signature_algorithm"]["algorithm"].dotted
    digest_name = signer["digest_algorithm"]["algorithm"].native
    digest_ok = False

    for attribute in signer["signed_attrs"] or []:
        if attribute["type"].native == "message_digest":
            expected = attribute["values"][0].native
            digest_ok = hashlib.new(digest_name, document).digest() == expected
            break

    if not digest_ok:
        raise SignatureError(
            "Контрольная сумма документа не совпадает: подпись относится к другому файлу."
        )

    verified = False
    note = ""
    if algorithm in GOST_OIDS:
        note = (
            "Подпись по ГОСТ Р 34.10: для проверки требуется СКЗИ (КриптоПро CSP) "
            "или ГОСТ-провайдер OpenSSL."
        )
    else:
        try:
            public_key = crypto_x509.load_der_x509_certificate(certificate.dump()).public_key()
            signed_bytes = signer["signed_attrs"].dump()
            # подписанные атрибуты хэшируются как SET OF, а не [0]
            signed_bytes = b"\x31" + signed_bytes[1:]
            hash_algorithm = HASHES[digest_name]()

            if isinstance(public_key, rsa.RSAPublicKey):
                public_key.verify(
                    signer["signature"].native, signed_bytes, padding.PKCS1v15(), hash_algorithm
                )
            elif isinstance(public_key, ec.EllipticCurvePublicKey):
                public_key.verify(
                    signer["signature"].native, signed_bytes, ec.ECDSA(hash_algorithm)
                )
            else:
                raise SignatureError("Алгоритм ключа не поддерживается для проверки.")
            verified = True
        except InvalidSignature as exc:
            raise SignatureError("Криптографическая подпись недействительна.") from exc
        except SignatureError:
            raise
        except Exception as exc:  # pragma: no cover
            note = f"Проверка подписи не выполнена: {exc}"

    return {
        "subject": _name(certificate)[:300],
        "serial": format(certificate.serial_number, "X")[:60],
        "issuer": certificate.issuer.human_friendly[:300],
        "valid_from": not_before,
        "valid_to": not_after,
        "algorithm": algorithm,
        "digest_ok": digest_ok,
        "verified": verified,
        "is_gost": algorithm in GOST_OIDS,
        "note": note,
    }
