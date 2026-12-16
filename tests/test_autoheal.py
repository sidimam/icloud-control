"""Prove della 3.56.2: la regola «giro fermo» dell'autoheal guarda anche i byte inviati. Campioni SINTETICI di rete e CPU:
un elenco delle cartelle lento ma vivo (poca CPU, poco in arrivo, ~1 MB inviato in 10 min) non va riavviato; un giro appeso su
una connessione morta (solo qualche ACK, anche con un filo di keep-alive in arrivo come il 5/11) sì.
Si lanciano nell'immagine come le altre: python3 -m unittest discover -s tests"""
import os, shutil, sys, tempfile, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI = os.path.join(ROOT, "gui")
sys.path.insert(0, GUI)


def _app():
    if "app" not in sys.modules:
        os.environ.setdefault("APP_DIR", tempfile.mkdtemp())
        os.makedirs(os.path.join(os.environ["APP_DIR"], "state"), exist_ok=True)
        cj = os.path.join(os.environ["APP_DIR"], "config.json")
        if not os.path.exists(cj):
            shutil.copy(os.path.join(GUI, "config.example.json"), cj)
    import app as A
    return A


PROC = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:     100       1    0    0    0     0          0         0      100       1    0    0    0     0       0          0
  eth0: 33249669   13862    0    0    0     0          0         0  2984326    9967    0    0    0     0       0          0
123 (python) S 1 1 1 0 -1 4194560 100 0 0 0 250 50 0 0 20 0 3 0 100 1000 100 18446744073709551615
"""


class Contatori(unittest.TestCase):
    def test_legge_rx_tx_e_cpu(self):
        A = _app()
        with mock.patch.object(A, "dexec", return_value=(0, PROC, "")):
            self.assertEqual(A.ah_counters("x"), (33249669, 3_000_000, 2984326))   # (250+50) tick da 10 ms

    def test_senza_programma_nessun_campione(self):
        A = _app()
        with mock.patch.object(A, "dexec", return_value=(0, PROC.rsplit("123 (", 1)[0], "")):
            self.assertIsNone(A.ah_counters("x"))


class GiroFermo(unittest.TestCase):
    def _gira(self, rx_kb_min, tx_kb_min, cpu_s_min, minuti=12, running_min=40, last_min=21):
        """Campiona ogni 2 minuti come ah_loop; ritorna la lista dei docker restart."""
        A = _app()
        ct = "iclouddr-prova"; A._ah_samples.pop(ct, None); A._ah_started.pop(ct, None)
        t = [1_800_000_000.0]; riavvii = []; eventi = []

        def cont(_c):
            m = (t[0] - 1_800_000_000.0) / 60
            return (int(10_000_000 + rx_kb_min * 1000 * m), int(5_000_000 + cpu_s_min * 1e6 * m), int(2_000_000 + tx_kb_min * 1000 * m))

        def sh(cmd, timeout=60):
            if cmd[:2] == ["docker", "restart"]: riavvii.append(cmd[2])
            return 0, "", ""
        with mock.patch.object(A, "inspect", return_value={"State": {"Running": True, "StartedAt": "2026-12-16T09:33:50Z"}}), \
             mock.patch.object(A, "d_auth_running", return_value=False), \
             mock.patch.object(A, "sync_cycles", return_value=[{"kind": "Drive", "running_min": running_min, "last_min": last_min}]), \
             mock.patch.object(A, "ah_counters", side_effect=cont), mock.patch.object(A, "sh", side_effect=sh), \
             mock.patch.object(A, "ah_events", side_effect=lambda: list(eventi)), mock.patch.object(A, "ah_log", side_effect=eventi.append), \
             mock.patch.object(A, "nset", return_value={"restart": False, "gave_up": False}), mock.patch.object(A, "notify"), \
             mock.patch.object(A.time, "time", side_effect=lambda: t[0]):
            for _ in range(minuti // 2 + 1):
                A.ah_check("prova", {"container": ct}, {})
                if riavvii: break
                t[0] += 120
        return riavvii, eventi

    def test_elenco_lento_ma_vivo_non_si_riavvia(self):
        # iclouddr-sdimambro il 16/12: ai riavvii 0,7-1,0 s di CPU e 0,2-3,8 MB ricevuti in 10 min; alle 11:35, a giro vivo,
        # +56 KB ricevuti e +97 KB inviati in 60 s. Qui: 0,08 s/min di CPU, 22 KB/min in arrivo, 60 KB/min inviati
        riavvii, _ = self._gira(rx_kb_min=22, tx_kb_min=60, cpu_s_min=0.08)
        self.assertEqual(riavvii, [])

    def test_connessione_morta_si_riavvia(self):
        # 5/11: ~1 KB/s di keep-alive in arrivo, CPU ferma, in uscita solo ACK (~4 KB/min)
        riavvii, eventi = self._gira(rx_kb_min=60, tx_kb_min=4, cpu_s_min=0.01)
        self.assertEqual(riavvii, ["iclouddr-prova"])
        self.assertIn("KB inviati", eventi[-1]["reason"])

    def test_tutto_fermo_si_riavvia(self):
        riavvii, _ = self._gira(rx_kb_min=0, tx_kb_min=0, cpu_s_min=0)
        self.assertEqual(riavvii, ["iclouddr-prova"])

    def test_prima_di_dieci_minuti_non_decide(self):
        riavvii, _ = self._gira(rx_kb_min=0, tx_kb_min=0, cpu_s_min=0, minuti=8)
        self.assertEqual(riavvii, [])

    def test_giro_lungo_senza_scaricare_si_riavvia_ancora(self):
        # il limite delle 4 ore non dipende dai byte inviati
        riavvii, eventi = self._gira(rx_kb_min=100, tx_kb_min=200, cpu_s_min=0.5, running_min=250)
        self.assertEqual(riavvii, ["iclouddr-prova"])
        self.assertIn("in corso da", eventi[-1]["reason"])


if __name__ == "__main__":
    unittest.main()
