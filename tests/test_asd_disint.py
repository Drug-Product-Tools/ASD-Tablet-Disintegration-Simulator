import asd_disint
import tabpore


def test_package_imports_alongside_tabpore():
    assert asd_disint.__version__
    assert tabpore.__version__
