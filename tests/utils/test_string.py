def test_generate_verification_code():
    from src.utils.string import generate_verification_code
    print('\n')
    print(generate_verification_code(size=8, only_number=True))
    print(generate_verification_code(size=6))
    print(generate_verification_code(size=64))


def test_get_uuid():
    from src.utils.string import get_uuid
    print('\n')
    print(get_uuid())
