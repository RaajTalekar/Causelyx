from pysnooper import get_write_function


def test_path_output_writes_trace_to_file(tmp_path):
    log_file = tmp_path / "trace.log"

    write = get_write_function(log_file)
    write("trace line\n")

    assert log_file.read_text() == "trace line\n"
