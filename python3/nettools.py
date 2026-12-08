"""A small wrapper library for easy TCP socket communication (Python 3).

Strings passed to the send methods are encoded as UTF-8; bytes are sent
unchanged. Receive methods return bytes.
"""
import socket
import sys

ENCODING = 'utf-8'


def _to_bytes(message):
    if isinstance(message, str):
        return message.encode(ENCODING)
    return bytes(message)


def _is_exit(data):
    # Clients such as telnet send "exit\r\n", so strip before comparing.
    return data.strip().lower() == b'exit'


class peer:
    """A connection accepted by a listening node."""

    def __init__(self, Connection, Address):
        self.connection = Connection
        self.address = Address
        print("New client connection created. {}".format(self.address))

    def loopback(self, buffer=1024):
        self.connection.sendall(b'Welcome to the party!\r\n')
        while True:
            data = self.connection.recv(buffer)
            if not data or _is_exit(data):
                break
            self.connection.sendall(b'Received: ' + data + b'\r\n')
        self.connection.close()

    def sendData(self, message, verb=0):
        try:
            self.connection.sendall(_to_bytes(message))
        except OSError as e:
            print('Send failed: {}'.format(e))
            self.connection.close()
            raise
        if verb > 0:
            print('Message sent successfully')

    def receiveData(self, bufferSize=4096):
        return self.connection.recv(bufferSize)

    def testLoop(self):
        self.connection.sendall(b'Welcome to the party!\r\n')
        i = 0
        while True:
            i += 1
            self.connection.sendall('Test {}'.format(i).encode(ENCODING))
            data = self.connection.recv(1024)
            if not data or _is_exit(data):
                break
        self.connection.close()

    def testMessage(self):
        self.connection.sendall(b'ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890')
        self.connection.close()

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class node:
    """A host that can either connect to a server or bind and listen."""

    def __init__(self, Hostname):
        self.hostname = Hostname
        self.connected = False
        self.bound = False
        self.socket = None

    def printIP(self):
        print('{} resolves to {}'.format(self.hostname, self.getIP()))

    def getIP(self):
        try:
            return socket.gethostbyname(self.hostname)
        except socket.gaierror:
            print('Hostname could not be resolved: ' + self.hostname)
            raise

    def connect(self, port=80, verb=0):
        if verb > 0:
            print('Connecting to', self.hostname, 'on port', port)
        try:
            self.socket = socket.create_connection((self.hostname, port))
            self.connected = True
            if verb > 0:
                print('Successfully Connected to ' + self.hostname)
        except OSError as e:
            self.connected = False
            print('Failed to connect to ' + self.hostname, e)

    def sendData(self, message='GET / HTTP/1.1\r\n\r\n', verb=0):
        try:
            self.socket.sendall(_to_bytes(message))
        except OSError as e:
            print('Send failed: {}'.format(e))
            raise
        if verb > 0:
            print('Message sent successfully')

    def receiveData(self, bufferSize=4096):
        return self.socket.recv(bufferSize)

    def bind(self, port=8000, verb=0):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Allow re-binding the port right after a previous run exits.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if verb > 0:
            print('Socket Created')
            print('Binding to', self.hostname, 'on port', port)
        try:
            self.socket.bind((self.hostname, port))
            self.bound = True
        except OSError as e:
            print('Bind failed: {}'.format(e))
            self.socket.close()
            raise
        if verb > 0:
            print('Socket Bind Complete.')

    def listen(self, backlog=1):
        self.socket.listen(backlog)

    def accept(self):
        """Wait for one client and return it as a peer."""
        con, adr = self.socket.accept()
        return peer(con, adr)

    def close(self):
        if self.socket is not None:
            self.socket.close()
        self.connected = False
        self.bound = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


if __name__ == "__main__":
    import random
    # Usage: python3 nettools.py [host]   (default: all interfaces)
    host = sys.argv[1] if len(sys.argv) > 1 else '0.0.0.0'

    with node(host) as recvServer, node(host) as sendServer:
        recvServer.bind(42002, verb=10)
        sendServer.bind(42001, verb=10)
        sendServer.listen(1)
        recvServer.listen(1)

        with sendServer.accept() as sendClient, recvServer.accept() as recvClient:
            count = 0
            while True:
                # Wait for the other side before sending the next message.
                if not recvClient.receiveData(1024):
                    break
                count += 1
                message = ''.join(str(int(random.random() < 0.98)) for _ in range(53))
                print(count, message)
                sendClient.sendData(message)
