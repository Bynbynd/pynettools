import socket
import sys


class peer():
    def __init__(self, Connection, Address):
        self.connection = Connection
        self.address = Address
        print "New client connection created. {}".format(self.address)

    def loopback(self, buffer=1024):
        self.connection.sendall('Welcome to the party!\r\n')
        while True:
            data = self.connection.recv(buffer)
            # Clients such as telnet send "exit\r\n", so strip before comparing.
            if not data or data.strip().lower() == 'exit':
                break
            self.connection.sendall('Received: ' + data + '\r\n')
        self.connection.close()

    def sendData(self, message, verb=0):
        try:
            self.connection.sendall(message)
        except socket.error as e:
            print 'Send failed: {}'.format(e)
            self.connection.close()
            raise
        if verb > 0:
            print 'Message sent successfully'

    def testLoop(self):
        self.connection.sendall('Welcome to the party!\r\n')
        i = 0
        while True:
            i = i + 1
            self.connection.sendall("Test " + str(i))
            data = self.connection.recv(1024)
            if not data or data.strip().lower() == 'exit':
                break
        self.connection.close()

    def testMessage(self):
        self.connection.sendall('ABCDEFGHIJKLMNOPQRSTUVWXYZ 1234567890')
        self.connection.close()

    def close(self):
        self.connection.close()


class node():
    def __init__(self, Hostname):
        self.hostname = Hostname
        self.connected = False
        self.bound = False
        self.socket = None

    def printIP(self):
        print self.hostname + ' resolves to ' + self.getIP()

    def getIP(self):
        try:
            return socket.gethostbyname(self.hostname)
        except socket.gaierror:
            print 'Hostname could not be resolved: ' + self.hostname
            raise

    def connect(self, port=80, verb=0):
        try:
            # create an AF_INET, STREAM socket (TCP)
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        except socket.error as e:
            print 'Failed to create socket: {}'.format(e)
            raise
        if verb > 0:
            print 'Socket Created'
            print 'Connecting to', self.hostname, 'on port', port
        try:
            self.socket.connect((self.getIP(), port))
            self.connected = True
            if verb > 0:
                print 'Successfully Connected to ' + self.hostname
        except Exception as e:
            self.connected = False
            print 'Failed to connect to ' + self.hostname, e

    def sendData(self, message='GET / HTTP/1.1\r\n\r\n', verb=0):
        try:
            self.socket.sendall(message)
        except socket.error as e:
            print 'Send failed: {}'.format(e)
            raise
        if verb > 0:
            print 'Message sent successfully'

    def receiveData(self, bufferSize=4096):
        return self.socket.recv(bufferSize)

    def bind(self, port=8000, verb=0):
        try:
            # create an AF_INET, STREAM socket (TCP)
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        except socket.error as e:
            print 'Failed to create socket: {}'.format(e)
            raise
        # Allow re-binding the port right after a previous run exits.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        if verb > 0:
            print 'Socket Created'
            print 'Binding to', self.hostname, 'on port', port
        try:
            self.socket.bind((self.hostname, port))
            self.bound = True
        except socket.error as e:
            print 'Bind failed: {}'.format(e)
            self.socket.close()
            raise
        if verb > 0:
            print 'Socket Bind Complete.'

    def close(self):
        if self.socket is not None:
            self.socket.close()
        self.connected = False
        self.bound = False


if __name__ == "__main__":
    import random
    # Usage: python nettools.py [host]   (default: all interfaces)
    host = sys.argv[1] if len(sys.argv) > 1 else '0.0.0.0'

    recvServer = node(host)
    recvServer.bind(42002, verb=10)

    sendServer = node(host)
    sendServer.bind(42001, verb=10)
    sendServer.socket.listen(1)
    con, adr = sendServer.socket.accept()
    sendClient = peer(con, adr)

    recvServer.socket.listen(1)
    con, adr = recvServer.socket.accept()
    recvClient = peer(con, adr)

    count = 0
    try:
        while True:
            # Wait for the other side before sending the next message.
            if not recvClient.connection.recv(1024):
                break
            count = count + 1
            message = ''.join(str(int(random.random() < 0.98)) for _ in range(53))
            print count, message
            sendClient.sendData(message)
    finally:
        sendClient.close()
        recvClient.close()
        sendServer.close()
        recvServer.close()
