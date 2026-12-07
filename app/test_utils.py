import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests
from kubernetes.client.rest import ApiException

import cast_utils
from k8s_utils import read_configMap, wait_for_kube_dns_on_node
from utils import basic_retry


class BasicRetryTests(unittest.TestCase):
    def test_client_error_is_not_retried(self):
        calls = 0

        @basic_retry(attempts=3, pause=0)
        def fail_with_client_error():
            nonlocal calls
            calls += 1
            response = requests.Response()
            response.status_code = 403
            response.url = "https://api.cast.ai/policies"
            raise requests.exceptions.HTTPError(response=response)

        with self.assertRaises(requests.exceptions.HTTPError):
            fail_with_client_error()

        self.assertEqual(calls, 1)

    def test_server_error_is_retried(self):
        calls = 0

        @basic_retry(attempts=3, pause=0)
        def fail_with_server_error():
            nonlocal calls
            calls += 1
            response = requests.Response()
            response.status_code = 500
            response.url = "https://api.cast.ai/policies"
            raise requests.exceptions.HTTPError(response=response)

        with self.assertRaises(requests.exceptions.HTTPError):
            fail_with_server_error()

        self.assertEqual(calls, 3)


class KubeDNSReadinessTests(unittest.TestCase):
    @staticmethod
    def _dns_pod(node_name, ready):
        return SimpleNamespace(
            spec=SimpleNamespace(node_name=node_name),
            status=SimpleNamespace(
                phase="Running",
                container_statuses=[SimpleNamespace(ready=ready)],
            ),
        )

    def test_waits_for_dns_on_hibernation_node(self):
        responses = [
            SimpleNamespace(items=[self._dns_pod("other-node", True)]),
            SimpleNamespace(items=[self._dns_pod("hibernation-node", False)]),
            SimpleNamespace(items=[self._dns_pod("hibernation-node", True)]),
        ]
        client = SimpleNamespace(calls=0)

        def list_namespaced_pod(namespace, label_selector, field_selector):
            self.assertEqual(namespace, "kube-system")
            self.assertEqual(label_selector, "k8s-app=kube-dns")
            self.assertEqual(field_selector, "spec.nodeName=hibernation-node")
            response = responses[client.calls]
            client.calls += 1
            return response

        client.list_namespaced_pod = list_namespaced_pod
        self.assertTrue(wait_for_kube_dns_on_node(client, "hibernation-node", attempts=3, pause=0))
        self.assertEqual(client.calls, 3)

    def test_dns_api_error_is_retried(self):
        client = SimpleNamespace(calls=0)

        def list_namespaced_pod(namespace, label_selector, field_selector):
            client.calls += 1
            if client.calls == 1:
                raise ApiException(status=503)
            return SimpleNamespace(items=[self._dns_pod("hibernation-node", True)])

        client.list_namespaced_pod = list_namespaced_pod
        self.assertTrue(wait_for_kube_dns_on_node(client, "hibernation-node", attempts=2, pause=0))
        self.assertEqual(client.calls, 2)

    def test_dns_readiness_wait_times_out(self):
        pods = SimpleNamespace(items=[self._dns_pod("other-node", True)])
        client = SimpleNamespace(list_namespaced_pod=lambda namespace, label_selector, field_selector: pods)

        with self.assertRaises(TimeoutError):
            wait_for_kube_dns_on_node(client, "hibernation-node", attempts=2, pause=0)


class ConfigMapReadTests(unittest.TestCase):
    def test_unexpected_api_exception_keeps_status(self):
        client = SimpleNamespace(
            read_namespaced_config_map=lambda **kwargs: (_ for _ in ()).throw(ApiException(status=401))
        )

        with self.assertRaises(ApiException) as context:
            read_configMap(client, "state", "castai-agent")

        self.assertEqual(context.exception.status, 401)

    def test_missing_config_map_uses_creation_branch(self):
        client = SimpleNamespace(calls=0, created_ns=None)

        def read_missing(**kwargs):
            client.calls += 1
            raise ApiException(status=404)

        client.read_namespaced_config_map = read_missing
        client.create_namespaced_config_map = lambda namespace, body: namespace

        with self.assertRaisesRegex(Exception, "ConfigMap creating; retrying to read"):
            read_configMap(client, "state", "castai-agent")

        self.assertEqual(client.calls, 1)


class StubResponse(dict):
    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        return None

    def raise_for_status(self):
        return None

    def json(self):
        return self


class StubSession:
    def __init__(self):
        self.body = None

    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        return None

    def post(self, url, json, headers):
        self.body = json
        return StubResponse({"operationId": "operation-1", "nodeId": "node-1"})

    def get(self, url, headers):
        return StubResponse({"done": True, "error": None})


class CastUtilsTests(unittest.TestCase):
    def test_hibernation_node_uses_default_configuration(self):
        session = StubSession()
        with patch.object(cast_utils, "Session", return_value=session):
            node_id = cast_utils.create_hibernation_node(
                "cluster-1", "https://api.cast.ai", "token",
                instance_type="m5a.large", k8s_taint="", labels="", cloud="EKS",
            )

        self.assertEqual(node_id, "node-1")
        self.assertEqual(session.body["configurationName"], "default")
        self.assertEqual(session.body["instanceType"], "m5a.large")
        self.assertEqual(session.body["volume"], {"size": 100})


if __name__ == "__main__":
    unittest.main()
