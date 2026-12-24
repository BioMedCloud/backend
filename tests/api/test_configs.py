import json
import math
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import status
from fastapi.testclient import TestClient
from polyfactory.factories.pydantic_factory import ModelFactory

from src.database.mysql.base import AlgorithmType
from src.schemas.config import ConfigFields
from src.utils.algorithm_registry import algorithm_registry
from tests.api.common import (ALGORITHM_TYPES, def_assert_get_items_empty,
                              def_get_functions)

from .test_auth import login

LOGIN_ROUTE = "/api/auth/token"
CONFIGS_ROUTE = "/api/configs"


class ConfigFieldsFactory(ModelFactory[ConfigFields]):
    """
    By experiment, ModelFactory can correctly handle Union.
    """
    # Ellipsis as placeholder
    ...


CONFIG_CONTENT_SCHEMAS = {
    AlgorithmType(id): model
    for id, model in algorithm_registry.pydantic_models.items()
}


def get_random_config_fields_dict(**kwargs: Any):
    # `type` must be the same as the type of `content`, so they can't be generated independently
    alg_type = AlgorithmType(kwargs.pop('type', None) or random.choice(ALGORITHM_TYPES))
    content = ModelFactory.create_factory(CONFIG_CONTENT_SCHEMAS[alg_type]).build()
    config = ConfigFieldsFactory.build(**kwargs, type=alg_type, content=content)
    return config.model_dump()


def assert_scalars_equal_with_float_tolerance(expected, actual):
    # A value (e.g. default value) of a float parameter may be an int.
    if isinstance(expected, float) or isinstance(actual, float):
        assert math.isclose(expected, actual, rel_tol=1e-5)
    else:
        assert expected == actual


def assert_equal_with_float_tolerance(expected_dict: dict, actual_dict: dict):
    # actual_dict can have extra keys, we won't check them
    for key in expected_dict.keys():
        expected_value = expected_dict[key]
        actual_value = actual_dict[key]
        if isinstance(expected_value, dict) and isinstance(actual_value, dict):
            # needs recursion when it's a nested dictionary
            assert_equal_with_float_tolerance(expected_value, actual_value)
        else:
            assert_scalars_equal_with_float_tolerance(expected_value, actual_value)


def create_config(cli: TestClient, access_token: str, config_fields) -> dict:
    response = cli.post(
        CONFIGS_ROUTE,
        headers={"Authorization": "Bearer " + access_token},
        # for `json`, we need a dict instead of a string
        json=config_fields
    )
    assert response.status_code == status.HTTP_201_CREATED, f"{response.content}"
    returned_config = response.json()
    assert_equal_with_float_tolerance(config_fields, returned_config)
    return returned_config


def create_random_config(cli: TestClient, access_token: str, **kwargs: Any):
    random_config = get_random_config_fields_dict(**kwargs)
    returned_config = create_config(cli, access_token, random_config)
    return random_config, returned_config


def test_create_config_with_fields_missing(client: TestClient):
    access_token = login(client)
    response = client.post(
        CONFIGS_ROUTE,
        headers={"Authorization": "Bearer " + access_token},
        json={
            "name": "some config",
            "type": ALGORITHM_TYPES[1]
        }
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_correct_create_config(client: TestClient):
    access_token = login(client)
    create_random_config(client, access_token)


assert_get_configs_empty = def_assert_get_items_empty(CONFIGS_ROUTE)


def test_get_configs_empty(client: TestClient):
    access_token = login(client)
    assert_get_configs_empty(client, access_token)


get_configs_and_total, get_configs_total = def_get_functions(CONFIGS_ROUTE)


def test_create_and_get_configs(client: TestClient):
    access_token = login(client)

    NUM_CONFIGS = 5
    for i in range(NUM_CONFIGS):
        create_random_config(client, access_token)
        assert get_configs_total(client, access_token) == i + 1

    # test pagination
    response = client.get(
        CONFIGS_ROUTE + "?current=1&page_size=2",
        headers={"Authorization": "Bearer " + access_token},
    )
    assert response.status_code == status.HTTP_200_OK
    json = response.json()
    assert len(json["data"]) == 2
    assert json["total"] == NUM_CONFIGS


def get_single_config(cli: TestClient, access_token: str):
    response = cli.get(
        CONFIGS_ROUTE + "?current=1&page_size=10",
        headers={"Authorization": "Bearer " + access_token},
    )
    assert response.status_code == status.HTTP_200_OK

    json = response.json()
    assert len(json["data"]) == 1
    assert json["total"] == 1
    return json["data"][0]


def test_create_config_content(client: TestClient):
    access_token = login(client)
    expected_config, _ = create_random_config(client, access_token)
    actual_config = get_single_config(client, access_token)
    assert_equal_with_float_tolerance(expected_config, actual_config)


def test_create_configs_with_only_required_fields(client: TestClient):
    access_token = login(client)

    for alg_type, model in algorithm_registry.pydantic_models.items():
        full_content = ModelFactory.create_factory(model).build()
        # Keep only required fields.
        content = {
            field_name: getattr(full_content, field_name)
            for field_name, field_info in model.model_fields.items()
            if field_info.is_required()
        }

        config_fields = {"name": "minimal config", "type": alg_type, "content": content}
        returned_config = create_config(client, access_token, config_fields)
        assert returned_config["type"] == alg_type
        returned_content = returned_config["content"]

        for name, field_info in model.model_fields.items():
            if name == "type":
                continue
            # Only check the optional parameters here.
            if not field_info.is_required():
                if field_info.default is None:
                    assert returned_content[name] is None
                else:
                    assert_scalars_equal_with_float_tolerance(
                        field_info.default, returned_content[name])


def test_smallest_subregion_size(client: TestClient):
    """The value returned must be the one that is stored and used by the job."""
    access_token = login(client)
    content = {"type": "two_d_gaussian", "pixel_size": 0.1, "subregion_size": 2}
    create_config(client, access_token, {"name": "small", "type": "two_d_gaussian", "content": content})
    assert get_single_config(client, access_token)["content"]["subregion_size"] == 2


def update_config(cli: TestClient, access_token: str, config_id: str, config_fields_dict):
    return cli.put(
        CONFIGS_ROUTE + f"/{config_id}",
        headers={"Authorization": "Bearer " + access_token},
        json=config_fields_dict,
    )


def update_config_with_random_data(cli: TestClient, access_token: str, config_id: str):
    random_config = get_random_config_fields_dict()
    update_config(cli, access_token, config_id, random_config)
    return random_config


def test_update_config_with_wrong_config_id(client: TestClient):
    access_token = login(client)
    create_random_config(client, access_token)
    new_expected_config = get_random_config_fields_dict()
    response = update_config(client, access_token, "WrongConfigId", new_expected_config)
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_multiple_update(client: TestClient):
    NUM_UPDATES = 3
    access_token = login(client)
    create_random_config(client, access_token)
    config_id = get_single_config(client, access_token)["id"]
    for _ in range(NUM_UPDATES):
        new_expected_config = get_random_config_fields_dict()
        response = update_config(client, access_token, config_id, new_expected_config)
        assert response.status_code == status.HTTP_200_OK
        returned_config = response.json()
        assert_equal_with_float_tolerance(new_expected_config, returned_config)
        actual_updated_config = get_single_config(client, access_token)
        # note that returned_config has more fields (created_at, updated_at) than new_expected_config
        assert_equal_with_float_tolerance(returned_config, actual_updated_config)


def get_config_ids(cli: TestClient, access_token: str) -> list[str]:
    response = cli.get(
        CONFIGS_ROUTE + "?current=1&page_size=20",
        headers={"Authorization": "Bearer " + access_token},
    )
    if response.status_code == status.HTTP_204_NO_CONTENT:
        return []
    json = response.json()
    configs: list[dict] = json["data"]
    return [config["id"] for config in configs]


def delete_config(cli: TestClient, access_token: str, config_id: str):
    return cli.delete(
        CONFIGS_ROUTE + f"/{config_id}",
        headers={"Authorization": "Bearer " + access_token}
    )


def delete_configs(cli: TestClient, access_token: str, config_ids: list[str]):
    query_params = "&".join([f"id[]={config_id}" for config_id in config_ids])
    return cli.delete(
        CONFIGS_ROUTE + '?' + query_params,
        headers={"Authorization": "Bearer " + access_token}
    )


def test_delete_with_wrong_config_id(client: TestClient):
    access_token = login(client)
    response = delete_config(client, access_token, "WrongConfigId")
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_single_delete(client: TestClient):
    access_token = login(client)
    create_random_config(client, access_token)
    config_id = get_single_config(client, access_token)["id"]
    response = delete_config(client, access_token, config_id)
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert_get_configs_empty(client, access_token)


def test_multiple_delete(client: TestClient):
    access_token = login(client)
    NUM_CONFIGS = 5
    for _ in range(NUM_CONFIGS):
        create_random_config(client, access_token)
    config_ids = get_config_ids(client, access_token)
    for config_id in config_ids:
        response = delete_config(client, access_token, config_id)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        NUM_CONFIGS -= 1
        assert NUM_CONFIGS == get_configs_total(client, access_token)


def test_batch_delete(client: TestClient):
    access_token = login(client)
    NUM_CONFIGS = 5

    for _ in range(NUM_CONFIGS):
        create_random_config(client, access_token)
    config_ids = get_config_ids(client, access_token)

    NUM_PARTITIONS = 2
    random.seed(0)
    random.shuffle(config_ids)
    # divide into nearly-equal-length partitions
    batches = [config_ids[i::NUM_PARTITIONS] for i in range(NUM_PARTITIONS)]
    for batch in batches:
        response = delete_configs(client, access_token, batch)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        NUM_CONFIGS -= len(batch)
        assert NUM_CONFIGS == get_configs_total(client, access_token)


DATETIME_STRING_FORMAT = '%Y-%m-%dT%H:%M:%SZ'


def test_utc_timestamps(client: TestClient):
    access_token = login(client)
    create_random_config(client, access_token)
    config = get_single_config(client, access_token)
    config_id = config["id"]
    created_at = config["created_at"]
    updated_at = config["updated_at"]
    # check sanity and format
    assert created_at == updated_at
    utc_timestamp_pattern = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')
    assert utc_timestamp_pattern.match(created_at)
    assert utc_timestamp_pattern.match(updated_at)

    # we need to sleep some time, otherwise the update is executed immediately,
    # and updated_at may be identical to created_at
    SLEEP_SECONDS = 5
    time.sleep(SLEEP_SECONDS)
    response = update_config(client, access_token, config_id, get_random_config_fields_dict())
    assert response.status_code == status.HTTP_200_OK
    updated_config = get_single_config(client, access_token)
    created_at = updated_config["created_at"]
    updated_at = updated_config["updated_at"]

    # check difference
    # parse the strings using format
    created_at_datetime = datetime.strptime(created_at, DATETIME_STRING_FORMAT)
    updated_at_datetime = datetime.strptime(updated_at, DATETIME_STRING_FORMAT)
    assert updated_at_datetime > created_at_datetime
    time_difference = updated_at_datetime - created_at_datetime
    TOLERANCE_SECONDS = 3
    assert time_difference > timedelta(seconds=SLEEP_SECONDS - TOLERANCE_SECONDS)
    assert time_difference < timedelta(seconds=SLEEP_SECONDS + TOLERANCE_SECONDS)

    # check value (with timezone info)
    updated_at_datetime = updated_at_datetime.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    time_difference = now - updated_at_datetime
    assert time_difference > timedelta()
    assert time_difference < timedelta(seconds=TOLERANCE_SECONDS)


def is_sorted(lst: list, order: str):
    expected_lst = sorted(lst, reverse=(order == 'descend'))
    return expected_lst == lst


def test_ill_formed_sort(client: TestClient):
    access_token = login(client)
    for sort in ["non-existent-column:ascend", "updated_at:", "updated_at:transcend"]:
        response = client.get(
            CONFIGS_ROUTE + f"?current=1&page_size=5&sort={sort}",
            headers={"Authorization": "Bearer " + access_token},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_sort(client: TestClient):
    access_token = login(client)
    NUM_CONFIGS = 5
    SLEEP_SECONDS = 1
    for _ in range(NUM_CONFIGS):
        # add sleeping intervals to get different timestamp values
        time.sleep(SLEEP_SECONDS)
        create_random_config(client, access_token)

    # update every config in a random order
    config_ids = get_config_ids(client, access_token)
    random.seed(0)
    random.shuffle(config_ids)
    for config_id in config_ids:
        time.sleep(SLEEP_SECONDS)
        update_config_with_random_data(client, access_token, config_id)

    columns = ["created_at", "updated_at"]
    orders = ['ascend', 'descend']
    for column in columns:
        for order in orders:
            response = client.get(
                CONFIGS_ROUTE + f"?current=1&page_size={NUM_CONFIGS}&sort={column}:{order}",
                headers={"Authorization": "Bearer " + access_token},
            )
            assert response.status_code == status.HTTP_200_OK
            json = response.json()
            configs = json["data"]
            assert len(configs) == NUM_CONFIGS
            assert json["total"] == NUM_CONFIGS
            # we only test datetime columns for now
            column_sorted = [datetime.strptime(config[column], DATETIME_STRING_FORMAT) for config in configs]
            assert is_sorted(column_sorted, order)


def test_ill_formed_filter(client: TestClient):
    access_token = login(client)
    for filter in ["type[]=NON_EXISTENT_ENUM_VALUE"]:
        response = client.get(
            CONFIGS_ROUTE + f"?{filter}",
            headers={"Authorization": "Bearer " + access_token},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_brackets_in_query_params(client: TestClient):
    access_token = login(client)
    # with and without brackets should both be accepted
    config_type = ALGORITHM_TYPES[1]
    for filter in [f"type={config_type}", f"type[]={config_type}"]:
        response = client.get(
            CONFIGS_ROUTE + f"?{filter}",
            headers={"Authorization": "Bearer " + access_token},
        )
        assert response.status_code == status.HTTP_204_NO_CONTENT


def list_dict_to_set_str(lst: list[dict]) -> set[str]:
    """
    We need to transform dict, which is unhashable, into something hashable,
    in order to check set equality later.
    """
    return {json.dumps(item) for item in lst}


def test_filter(client: TestClient):
    access_token = login(client)
    NUM_CONFIGS_OF_EACH_TYPE = 2
    config_types = set(ALGORITHM_TYPES)
    # create configs of different types
    for config_type in config_types:
        for _ in range(NUM_CONFIGS_OF_EACH_TYPE):
            create_random_config(client, access_token, type=config_type)

    # check results of filtering
    for config_type in config_types:
        configs, _ = get_configs_and_total(client, access_token, f"type[]={config_type}")
        assert len(configs) == NUM_CONFIGS_OF_EACH_TYPE
        # get complement using set difference
        other_config_types = config_types - {config_type}
        query_params = "&".join([f"type[]={config_type}" for config_type in other_config_types])
        other_configs, _ = get_configs_and_total(client, access_token, query_params)
        assert len(other_configs) == len(other_config_types) * NUM_CONFIGS_OF_EACH_TYPE
        all_configs, _ = get_configs_and_total(client, access_token)
        # assert universal set ==  union(one set, complement)
        assert list_dict_to_set_str(all_configs) == list_dict_to_set_str(configs) | list_dict_to_set_str(other_configs)

        # test filter + pagination
        # the page size is total (filtered) size - 1,
        # page #1 should have (total - 1) configs
        configs, total = get_configs_and_total(
            client, access_token,
            f"page_size={NUM_CONFIGS_OF_EACH_TYPE-1}&type[]={config_type}")
        assert len(configs) == NUM_CONFIGS_OF_EACH_TYPE - 1
        assert total == NUM_CONFIGS_OF_EACH_TYPE
        # page #2 should have 1 remaining config
        configs, total = get_configs_and_total(
            client, access_token,
            f"current=2&page_size={NUM_CONFIGS_OF_EACH_TYPE-1}&type[]={config_type}")
        assert len(configs) == 1
        assert total == NUM_CONFIGS_OF_EACH_TYPE

    # filtering with all the possible values is equivalent to no filtering
    all_configs, _ = get_configs_and_total(client, access_token)
    query_params = "&".join([f"type[]={config_type}" for config_type in config_types])
    filtered_configs, _ = get_configs_and_total(client, access_token, query_params)
    assert list_dict_to_set_str(all_configs) == list_dict_to_set_str(filtered_configs)


def test_search(client: TestClient):
    access_token = login(client)
    CONFIG_NAMES = {"ABC", "BCD", "CDE", "A B C",
                    # test Chinese/Unicode characters
                    "甲乙丙", "乙丙丁", "丙丁戊", "甲 乙 丙"}
    for name in CONFIG_NAMES:
        create_random_config(client, access_token, name=name)

    # test exact match
    for name in CONFIG_NAMES:
        configs, total = get_configs_and_total(client, access_token, f"name={name}")
        assert len(configs) == 1
        assert total == 1

    # test substring/non-existent searches
    SEARCHES = ["A", "BC", "CD", "E", "Z", "ABCDE",
                "甲", "乙丙", "丙丁", "戊", "字", "甲乙丙丁戊"]
    for search in SEARCHES:
        configs, _ = get_configs_and_total(client, access_token, f"name={search}")
        # use `in` operator to check substring relationship (case-sensitive)
        expected_names = set(filter(lambda name: search in name, CONFIG_NAMES))
        actual_names = {config["name"] for config in configs}
        assert expected_names == actual_names
