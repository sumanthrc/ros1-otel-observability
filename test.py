import rosbag

with rosbag.Bag('exr1-no260-xavier_std_bag_2026-05-03-00-44-00_260_low_connection_manual.bag') as bag:
    for conn in bag._connections.values():
        if 'DriveStatus' in conn.datatype:
            print(conn.msg_def)
            break
