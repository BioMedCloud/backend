import base64
import secrets
import string
import uuid

import bcrypt


def generate_verification_code(size: int = 6, only_number: bool = False,
                               punctuation: bool = False) -> str:
    """
    Generate a secure, random verification token.

    Args:
    :param punctuation: 控制是否有标点符号
    :param size: Length of the token. Default is 8 characters.
    :param only_number: 是否是纯数字
    Returns:
        str: A random verification token.

    """
    if only_number:
        characters = string.digits
        token = ''.join(secrets.choice(characters) for i in range(size))
    else:
        if punctuation:
            characters = string.ascii_letters + string.digits + string.punctuation
            token = ''.join(secrets.choice(characters) for i in range(size))
        else:
            characters = string.ascii_letters + string.digits
            token = ''.join(secrets.choice(characters) for i in range(size))
    return token


def get_uuid() -> str:
    """
    生成uuid

    :return: str(uuid)
    """
    return str(uuid.uuid4())


def get_password_hash(password: str) -> str:
    salt = bcrypt.gensalt()
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), salt)
    # 将二进制哈希密码编码为字符串
    return base64.b64encode(hashed_password).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        decoded_hashed_password = base64.b64decode(hashed_password.encode('utf-8'))
        return bcrypt.checkpw(plain_password.encode('utf-8'), decoded_hashed_password)
    except ValueError:
        # accounts created by a Google or GitHub login have no password hash
        return False


def get_task_output_folder(task_id: str) -> str:
    return f"tasks/{task_id}/output/"
