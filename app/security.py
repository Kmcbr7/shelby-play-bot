import hashlib
import hmac
import secrets
import os
from cryptography.fernet import Fernet

def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return salt.hex() + ':' + digest.hex()

def verify_password(password, stored):
    try:
        salt, expected = stored.split(':')
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False

def encrypt(text):
    return Fernet(os.environ['ENCRYPTION_KEY'].encode()).encrypt(text.encode()).decode()

def decrypt(text):
    return Fernet(os.environ['ENCRYPTION_KEY'].encode()).decrypt(text.encode()).decode()

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()
