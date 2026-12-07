import unittest
from types import SimpleNamespace

import requests
from tenacity import RetryError

from k8s_utils import wait_for_kube_dns_on_node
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

        with self.assertRaises(RetryError) as context:
            fail_with_server_error()

        self.assertEqual(calls, 3)
        self.assertIsInstance(
            context.exception.last_attempt.exception(),
            requests.exceptions.HTTPError,
        )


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

        def list_namespaced_pod(namespace, label_selector):
            self.assertEqual(namespace, "kube-system")
            self.assertEqual(label_selector, "k8s-app=kube-dns")
            response = responses[client.calls]
            client.calls += 1
            return response

        client.list_namespaced_pod = list_namespaced_pod
        self.assertTrue(wait_for_kube_dns_on_node(client, "hibernation-node", attempts=3, pause=0))
        self.assertEqual(client.calls, 3)

    def test_dns_readiness_wait_times_out(self):
        pods = SimpleNamespace(items=[self._dns_pod("other-node", True)])
        client = SimpleNamespace(list_namespaced_pod=lambda namespace, label_selector: pods)

        with self.assertRaises(TimeoutError):
            wait_for_kube_dns_on_node(client, "hibernation-node", attempts=2, pause=0)


if __name__ == "__main__":
    unittest.main()
