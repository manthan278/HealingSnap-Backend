"""

# This code is compatible with React, not React Native.

from Crypto.Cipher import AES
from Crypto.Protocol.KDF import PBKDF2
from Crypto.Util.Padding import pad, unpad
from Crypto.Hash import SHA256
import base64
import os

# Retrieve environment variables or use default values
ENCRYPTION_PASSWORD = os.getenv("ENCRYPTION_PASSWORD")
ENCRYPTION_SALT_BASE64 = os.getenv("ENCRYPTION_SALT")  # Base64-encoded salt

# Decode the Base64-encoded salt to bytes
STATIC_SALT = base64.b64decode(ENCRYPTION_SALT_BASE64)

# PBKDF2 Parameters
KDF_ITERATIONS = 100000
KDF_KEY_LENGTH = 32  # 32 bytes for AES-256
KDF_ALGORITHM = SHA256  # Correct usage

def generate_key(password: str, salt: bytes) -> bytes:

    #  Derives a symmetric key using PBKDF2 with SHA256.

    key = PBKDF2(
        password,
        salt,
        dkLen=KDF_KEY_LENGTH,
        count=KDF_ITERATIONS,
        hmac_hash_module=KDF_ALGORITHM
    )
    return key

def encrypt_data(data: str) -> str:

    # Encrypts the provided data using AES-CBC with PKCS7 padding.

    # Derive the key
    key = generate_key(ENCRYPTION_PASSWORD, STATIC_SALT)  # 32 bytes
    iv = os.urandom(16)  # 16 bytes for AES-CBC IV

    # Initialize the cipher
    cipher = AES.new(key, AES.MODE_CBC, iv)

    # Apply PKCS7 padding
    padded_data = pad(data.encode('utf-8'), AES.block_size)

    # Encrypt the data
    ciphertext = cipher.encrypt(padded_data)

    # Prepend IV to ciphertext for use in decryption
    iv_ciphertext = iv + ciphertext

    # Encode the combined IV and ciphertext to Base64
    encrypted_data = base64.b64encode(iv_ciphertext).decode('utf-8')

    return encrypted_data

def decrypt_data(encrypted_text: str) -> str:

    # Decrypts the provided Base64-encoded ciphertext using AES-CBC with PKCS7 padding.

    # Derive the key
    key = generate_key(ENCRYPTION_PASSWORD, STATIC_SALT)  # 32 bytes
    iv_ciphertext = base64.b64decode(encrypted_text)

    # Extract IV and ciphertext
    iv = iv_ciphertext[:16]  # First 16 bytes for IV
    ciphertext = iv_ciphertext[16:]

    cipher = AES.new(key, AES.MODE_CBC, iv)
    padded_plaintext = cipher.decrypt(ciphertext)

    # Remove PKCS7 padding
    plaintext_bytes = unpad(padded_plaintext, AES.block_size)

    # Convert bytes to string
    plaintext = plaintext_bytes.decode('utf-8')

    return plaintext
"""

"""
    This code is compatible with React Native.
"""

import os
import base64
import hashlib
import json
from typing import Any, Union

from fastapi import HTTPException
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad


class EncryptionService:
    def __init__(self, password: str, salt: str):
        """
        Initialize the EncryptionService with a password and salt.
        Derive the encryption key using SHA-256.
        """
        if not password or not salt:
            raise ValueError("ENCRYPTION_PASSWORD and ENCRYPTION_SALT must be provided.")

        self.password = password
        self.salt = salt
        self.key = self.generate_key()

    def generate_key(self) -> bytes:
        """
        Derive a 32-byte key using SHA-256 hash of password concatenated with salt.
        """
        concatenated = self.password + self.salt
        key = hashlib.sha256(concatenated.encode('utf-8')).digest()
        return key

    def encrypt_data(self, plaintext: Union[str, Any]) -> str:
        """
        Encrypt the plaintext (string or JSON-serializable object) using AES-CBC with PKCS#7 padding.
        Returns the Base64-encoded string of IV concatenated with ciphertext.
        """
        if isinstance(plaintext, (dict, list)):
            plaintext_str = json.dumps(plaintext)
        elif isinstance(plaintext, str):
            plaintext_str = plaintext
        else:
            raise ValueError("Plaintext must be a string or JSON-serializable object.")

        # Generate a random 16-byte IV
        iv = os.urandom(16)

        # Initialize cipher
        cipher = AES.new(self.key, AES.MODE_CBC, iv)

        # Pad plaintext to block size
        padded_plaintext = pad(plaintext_str.encode('utf-8'), AES.block_size, style='pkcs7')

        # Encrypt
        ciphertext = cipher.encrypt(padded_plaintext)

        # Concatenate IV and ciphertext
        iv_ciphertext = iv + ciphertext

        # Base64 encode
        encrypted_b64 = base64.b64encode(iv_ciphertext).decode('utf-8')

        return encrypted_b64

    def decrypt_data(self, encrypted_b64: str) -> Union[str, Any]:
        """
        Decrypt the Base64-encoded string (IV + ciphertext) using AES-CBC with PKCS#7 padding.
        Returns the decrypted plaintext string or JSON object.
        """
        try:
            # Base64 decode
            iv_ciphertext = base64.b64decode(encrypted_b64)
        except base64.binascii.Error:
            raise HTTPException(status_code=400, detail="Invalid Base64 encoding.")

        if len(iv_ciphertext) < AES.block_size:
            raise HTTPException(status_code=400, detail="Invalid encrypted data. Too short.")

        # Extract IV and ciphertext
        iv = iv_ciphertext[:AES.block_size]
        ciphertext = iv_ciphertext[AES.block_size:]

        # Initialize cipher
        cipher = AES.new(self.key, AES.MODE_CBC, iv)

        # Decrypt
        padded_plaintext = cipher.decrypt(ciphertext)

        try:
            # Unpad plaintext
            plaintext_bytes = unpad(padded_plaintext, AES.block_size, style='pkcs7')
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid padding.")

        # Decode to UTF-8 string
        plaintext_str = plaintext_bytes.decode('utf-8')

        # Attempt to deserialize JSON string back to object
        try:
            decrypted_json = json.loads(plaintext_str)
            return decrypted_json
        except json.JSONDecodeError:
            return plaintext_str  # If not JSON, return as string


# Configuration (Use environment variables in production for security)
ENCRYPTION_PASSWORD = os.getenv("ENCRYPTION_PASSWORD")
ENCRYPTION_SALT = os.getenv("ENCRYPTION_SALT")

if not ENCRYPTION_PASSWORD or not ENCRYPTION_SALT:
    raise ValueError("ENCRYPTION_PASSWORD and ENCRYPTION_SALT must be set as environment variables.")

# Create a single instance of EncryptionService
encryption_service_instance = EncryptionService(password=ENCRYPTION_PASSWORD, salt=ENCRYPTION_SALT)

# Dependency to provide the singleton EncryptionService instance
def get_encryption_service() -> EncryptionService:
    return encryption_service_instance
