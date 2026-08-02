import redis
import msgpack

class RedisStreamClient:
    """
    Utility wrapper for publishing and consuming Redis Streams.
    Optimized for production-grade binary transport using MessagePack.
    """
    def __init__(self, redis_url: str = "redis://localhost:6379/0"):
        # We don't use decode_responses=True because we want raw bytes for msgpack
        self.client = redis.from_url(redis_url, decode_responses=False)

    def publish_message(self, stream_name: str, payload: dict, max_len: int = 10000):
        """
        Publishes a message to a Redis Stream using msgpack for high-performance binary transport.
        """
        try:
            # Pack the entire payload into a single binary field 'data'
            packed_data = msgpack.packb(payload, use_bin_type=True)
            
            message_id = self.client.xadd(
                name=stream_name, 
                fields={b'data': packed_data}, 
                maxlen=max_len, 
                approximate=True
            )
            return message_id
        except Exception as e:
            import sys
            sys.stderr.write(f"Error publishing binary to {stream_name}: {e}\n")
            sys.stderr.flush()
            return None

    def create_consumer_group(self, stream_name: str, group_name: str):
        """
        Creates a consumer group for a stream.
        """
        try:
            self.client.xgroup_create(name=stream_name, groupname=group_name, id='$', mkstream=True)
        except redis.exceptions.ResponseError as e:
            if "BUSYGROUP" in str(e):
                pass
            else:
                raise e

    def consume_messages(self, stream_name: str, group_name: str, consumer_name: str, count: int = 10, block_ms: int = 2000):
        """
        Consumes binary messages as part of a consumer group and unpacks them via msgpack.
        """
        try:
            streams = {stream_name: b'>'}
            response = self.client.xreadgroup(
                groupname=group_name,
                consumername=consumer_name,
                streams=streams,
                count=count,
                block=block_ms
            )
            
            messages = []
            if response:
                for stream, stream_msgs in response:
                    for message_id, payload in stream_msgs:
                        # The payload is {b'data': b'packed_bytes'}
                        if b'data' in payload:
                            try:
                                unpacked = msgpack.unpackb(payload[b'data'], raw=False)
                                messages.append({
                                    "id": message_id.decode('utf-8'),
                                    "payload": unpacked
                                })
                            except Exception as decode_err:
                                print(f"Failed to unpack msgpack: {decode_err}")
            return messages
        except Exception as e:
            print(f"Error consuming from {stream_name}: {e}")
            return []

    def acknowledge_message(self, stream_name: str, group_name: str, message_id: str):
        """
        Acknowledge a message.
        """
        try:
            self.client.xack(stream_name, group_name, message_id)
        except Exception as e:
            print(f"Error acknowledging message {message_id}: {e}")

    def set_bytes(self, key: str, value: bytes, ex: int = None):
        """
        Store raw bytes under a Redis key.
        Used for cross-container frame sharing (e.g., key='frame:test_camera').
        
        Args:
            key: Redis key to store under.
            value: Raw bytes to store (e.g., JPEG frame).
            ex: Optional TTL in seconds.
        """
        try:
            self.client.set(key, value, ex=ex)
        except Exception as e:
            import sys
            sys.stderr.write(f"Error writing bytes to Redis key {key}: {e}\n")
            sys.stderr.flush()

    def get_bytes(self, key: str) -> bytes:
        """
        Retrieve raw bytes stored under a Redis key.
        Returns None if key does not exist.
        """
        try:
            return self.client.get(key)
        except Exception as e:
            import sys
            sys.stderr.write(f"Error reading bytes from Redis key {key}: {e}\n")
            sys.stderr.flush()
            return None



# ==============================================================================
# Examples
# ==============================================================================

if __name__ == "__main__":
    import os
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    client = RedisStreamClient(redis_url=redis_url)

    STREAM_NAME = "frames_stream"
    GROUP_NAME = "inference_group"
    CONSUMER_NAME = "inference_worker_1"

    print("--- Redis Stream Example ---")

    # 1. Ensure consumer group exists
    client.create_consumer_group(STREAM_NAME, GROUP_NAME)

    # 2. Producer: Publish a mock frame
    mock_frame_payload = {
        "camera_id": "cam_front_door",
        "frame_id": "1045",
        "timestamp": str(time.time()),
        "image_base64": "/9j/4AAQSkZJRgABAQEAAAAAAAD...", # truncated for example
        "width": "1920",
        "height": "1080"
    }
    
    msg_id = client.publish_message(STREAM_NAME, mock_frame_payload)
    print(f"[Producer] Published Frame msg_id: {msg_id}")

    # 3. Consumer: Read the frame
    print(f"[Consumer] Listening for messages on {STREAM_NAME}...")
    messages = client.consume_messages(
        stream_name=STREAM_NAME,
        group_name=GROUP_NAME,
        consumer_name=CONSUMER_NAME,
        count=1,
        block_ms=5000
    )

    if messages:
        for msg in messages:
            print(f"[Consumer] Received Message ID {msg['id']}")
            print(f"[Consumer] Payload: {msg['payload']}")
            
            # 4. Acknowledge it so it's not re-read
            client.acknowledge_message(STREAM_NAME, GROUP_NAME, msg['id'])
            print(f"[Consumer] Acknowledged {msg['id']}")
    else:
        print("[Consumer] No messages received.")
