from flask import Flask, render_template, request, jsonify, session
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
import os
from datetime import datetime
import uuid
import json

app = Flask(__name__)
app.config['SECRET_KEY'] = 'change-this-to-a-random-secret-key'
app.config['UPLOAD_FOLDER'] = 'static/uploads'

# Database configuration
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///chat_app.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
migrate = Migrate(app, db)
socketio = SocketIO(app, cors_allowed_origins="*")

# Create upload directory if it doesn't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Database Models
class User(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    sid = db.Column(db.String(120), unique=True, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    online = db.Column(db.Boolean, default=False)
    
    # Relationships
    room_memberships = db.relationship('RoomMember', backref='user', lazy=True)
    messages = db.relationship('Message', backref='user', lazy=True)
    private_room_memberships = db.relationship('PrivateRoomMember', backref='user', lazy=True)
    group_invitations = db.relationship('GroupInvitation', backref='user', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Room(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(80), unique=True, nullable=False)
    is_public = db.Column(db.Boolean, default=True)
    created_by = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationships
    members = db.relationship('RoomMember', backref='room', lazy=True)
    messages = db.relationship('Message', backref='room', lazy=True)

class RoomMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    room_id = db.Column(db.String(36), db.ForeignKey('room.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)

class PrivateRoom(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='pending')  # pending, accepted, rejected
    
    # Relationships
    members = db.relationship('PrivateRoomMember', backref='private_room', lazy=True)
    messages = db.relationship('PrivateMessage', backref='private_room', lazy=True)

class PrivateRoomMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    private_room_id = db.Column(db.String(36), db.ForeignKey('private_room.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    room_id = db.Column(db.String(36), db.ForeignKey('room.id'), nullable=False)
    content = db.Column(db.Text, nullable=True)
    attachment_path = db.Column(db.String(200), nullable=True)
    attachment_original_name = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class PrivateMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    private_room_id = db.Column(db.String(36), db.ForeignKey('private_room.id'), nullable=False)
    content = db.Column(db.Text, nullable=True)
    attachment_path = db.Column(db.String(200), nullable=True)
    attachment_original_name = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class GroupInvitation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    room_id = db.Column(db.String(36), db.ForeignKey('room.id'), nullable=False)
    invited_by = db.Column(db.String(36), db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, accepted, rejected
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# Initialize default rooms
def init_default_rooms():
    default_rooms = ['general', 'random', 'support']
    for room_name in default_rooms:
        room = Room.query.filter_by(name=room_name).first()
        if not room:
            room = Room(name=room_name, is_public=True)
            db.session.add(room)
    db.session.commit()

# Expanded allowed file extensions to include more file types
ALLOWED_EXTENSIONS = {
    'txt', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 
    'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx',
    'zip', 'rar', 'mp3', 'mp4', 'avi', 'mov',
    'html', 'css', 'js', 'py', 'java', 'cpp'
}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Initialize the database and create default rooms
def initialize_database():
    with app.app_context():
        db.create_all()
        init_default_rooms()

# Call the initialization function
initialize_database()

# Authentication routes
@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')
    
    user = User.query.filter_by(email=email).first()
    if user and user.check_password(password):
        session['user_id'] = user.id
        return jsonify({'success': True, 'username': user.username})
    else:
        return jsonify({'success': False, 'message': 'Invalid email or password'})

@app.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    username = data.get('username')
    email = data.get('email')
    password = data.get('password')
    
    if User.query.filter_by(email=email).first():
        return jsonify({'success': False, 'message': 'Email already exists'})
    
    if User.query.filter_by(username=username).first():
        return jsonify({'success': False, 'message': 'Username already exists'})
    
    user = User(username=username, email=email)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    
    session['user_id'] = user.id
    return jsonify({'success': True, 'username': user.username})

@app.route('/logout')
def logout():
    session.pop('user_id', None)
    return jsonify({'success': True})

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'})
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'})
    
    if file and allowed_file(file.filename):
        # Generate unique filename while preserving extension
        file_ext = file.filename.rsplit('.', 1)[1].lower()
        unique_filename = f"{uuid.uuid4().hex}.{file_ext}"
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(file_path)
        
        return jsonify({
            'success': True,
            'filename': file.filename,
            'unique_name': unique_filename,
            'url': f'/static/uploads/{unique_filename}'
        })
    
    return jsonify({'error': 'File type not allowed. Allowed types: ' + ', '.join(ALLOWED_EXTENSIONS)})

@socketio.on('connect')
def handle_connect():
    print('Client connected')

@socketio.on('disconnect')
def handle_disconnect():
    user = User.query.filter_by(sid=request.sid).first()
    if user:
        user.online = False
        user.sid = None
        db.session.commit()
        print(f'User {user.username} disconnected')
        emit('user_status', {'username': user.username, 'online': False}, broadcast=True)

@socketio.on('authenticate')
def handle_authenticate(data):
    user_id = data.get('user_id')
    user = User.query.filter_by(id=user_id).first()
    if user:
        user.sid = request.sid
        user.online = True
        db.session.commit()
        emit('authenticated', {'username': user.username})
        emit('user_status', {'username': user.username, 'online': True}, broadcast=True)

@socketio.on('join')
def handle_join(data):
    user_id = data.get('user_id')
    room_name = data.get('room', 'general')
    
    user = User.query.filter_by(id=user_id).first()
    if not user:
        emit('error', {'message': 'User not found'})
        return
    
    # Find or create room
    room = Room.query.filter_by(name=room_name).first()
    if not room:
        room = Room(name=room_name, is_public=True, created_by=user_id)
        db.session.add(room)
        db.session.commit()
    
    # Check if user is already in the room
    existing_membership = RoomMember.query.filter_by(user_id=user.id, room_id=room.id).first()
    if not existing_membership:
        # Add user to the new room
        membership = RoomMember(user_id=user.id, room_id=room.id)
        db.session.add(membership)
        db.session.commit()
    
    join_room(room_name)
    
    # Get room history
    messages = Message.query.filter_by(room_id=room.id).order_by(Message.created_at.asc()).all()
    message_history = []
    for msg in messages:
        message_history.append({
            'username': msg.user.username,
            'message': msg.content,
            'timestamp': msg.created_at.strftime('%H:%M:%S'),
            'attachment': {
                'original_name': msg.attachment_original_name,
                'url': f'/static/uploads/{msg.attachment_path}' if msg.attachment_path else None
            } if msg.attachment_path else None
        })
    
    # Send room history
    emit('room_history', {'messages': message_history})
    
    # Notify others
    emit('user_joined', {'username': user.username, 'room': room_name}, room=room_name)
    print(f'User {user.username} joined room {room_name}')

@socketio.on('create_group')
def handle_create_group(data):
    user_id = data.get('user_id')
    group_name = data.get('group_name')
    user_ids = data.get('user_ids', [])
    
    user = User.query.filter_by(id=user_id).first()
    if not user:
        emit('error', {'message': 'User not found'})
        return
    
    # Check if group name already exists
    existing_room = Room.query.filter_by(name=group_name).first()
    if existing_room:
        emit('error', {'message': 'Group name already exists'})
        return
    
    # Create new group
    room = Room(name=group_name, is_public=False, created_by=user_id)
    db.session.add(room)
    db.session.commit()
    
    # Add creator as admin
    membership = RoomMember(user_id=user_id, room_id=room.id, is_admin=True)
    db.session.add(membership)
    
    # Add other users with invitations
    for invited_user_id in user_ids:
        invitation = GroupInvitation(
            user_id=invited_user_id,
            room_id=room.id,
            invited_by=user_id,
            status='pending'
        )
        db.session.add(invitation)
        
        # Notify invited user
        invited_user = User.query.filter_by(id=invited_user_id).first()
        if invited_user and invited_user.sid:
            emit('group_invitation', {
                'group_id': room.id,
                'group_name': group_name,
                'invited_by': user.username
            }, room=invited_user.sid)
    
    db.session.commit()
    
    emit('group_created', {'group_id': room.id, 'group_name': group_name})
    print(f'Group {group_name} created by {user.username}')

@socketio.on('respond_group_invitation')
def handle_respond_group_invitation(data):
    user_id = data.get('user_id')
    group_id = data.get('group_id')
    accept = data.get('accept')
    
    user = User.query.filter_by(id=user_id).first()
    if not user:
        emit('error', {'message': 'User not found'})
        return
    
    room = Room.query.filter_by(id=group_id).first()
    if not room:
        emit('error', {'message': 'Group not found'})
        return
    
    invitation = GroupInvitation.query.filter_by(user_id=user_id, room_id=group_id).first()
    if not invitation:
        emit('error', {'message': 'Invitation not found'})
        return
    
    if accept:
        # Add user to group
        membership = RoomMember(user_id=user_id, room_id=group_id)
        db.session.add(membership)
        invitation.status = 'accepted'
        
        # Notify group members
        members = RoomMember.query.filter_by(room_id=group_id).all()
        for member in members:
            member_user = User.query.filter_by(id=member.user_id).first()
            if member_user and member_user.sid:
                emit('user_joined_group', {
                    'username': user.username,
                    'group_name': room.name
                }, room=member_user.sid)
        
        emit('group_joined', {'group_id': group_id, 'group_name': room.name})
    else:
        invitation.status = 'rejected'
        emit('group_invitation_rejected', {'group_name': room.name})
    
    db.session.commit()

@socketio.on('delete_group')
def handle_delete_group(data):
    user_id = data.get('user_id')
    group_id = data.get('group_id')
    
    user = User.query.filter_by(id=user_id).first()
    if not user:
        emit('error', {'message': 'User not found'})
        return
    
    room = Room.query.filter_by(id=group_id).first()
    if not room:
        emit('error', {'message': 'Group not found'})
        return
    
    # Check if user is admin of the group
    membership = RoomMember.query.filter_by(user_id=user_id, room_id=group_id, is_admin=True).first()
    if not membership:
        emit('error', {'message': 'Only group admins can delete groups'})
        return
    
    # Notify all members
    members = RoomMember.query.filter_by(room_id=group_id).all()
    for member in members:
        member_user = User.query.filter_by(id=member.user_id).first()
        if member_user and member_user.sid:
            emit('group_deleted', {'group_name': room.name}, room=member_user.sid)
    
    # Delete all related data
    Message.query.filter_by(room_id=group_id).delete()
    RoomMember.query.filter_by(room_id=group_id).delete()
    GroupInvitation.query.filter_by(room_id=group_id).delete()
    db.session.delete(room)
    db.session.commit()
    
    emit('group_deleted_success', {'group_id': group_id})

@socketio.on('delete_message')
def handle_delete_message(data):
    user_id = data.get('user_id')
    message_id = data.get('message_id')
    is_private = data.get('is_private', False)
    
    user = User.query.filter_by(id=user_id).first()
    if not user:
        emit('error', {'message': 'User not found'})
        return
    
    if is_private:
        message = PrivateMessage.query.filter_by(id=message_id, user_id=user_id).first()
        if message:
            # Notify all members of the private room
            emit('message_deleted', {'message_id': message_id}, room=message.private_room_id)
            db.session.delete(message)
            db.session.commit()
    else:
        message = Message.query.filter_by(id=message_id).first()
        if message:
            # Check if user is the sender or a group admin
            membership = RoomMember.query.filter_by(
                user_id=user_id, 
                room_id=message.room_id,
                is_admin=True
            ).first()
            
            if message.user_id == user_id or membership:
                # Notify all members of the room
                emit('message_deleted', {'message_id': message_id}, room=message.room.name)
                db.session.delete(message)
                db.session.commit()
            else:
                emit('error', {'message': 'You can only delete your own messages'})

@socketio.on('create_private_room')
def handle_create_private_room(data):
    user1_id = data.get('user_id')
    user2_name = data.get('username')
    
    # Get current user
    user1 = User.query.filter_by(id=user1_id).first()
    if not user1:
        emit('error', {'message': 'User not found'})
        return
    
    # Find user2 by username
    user2 = User.query.filter_by(username=user2_name).first()
    if not user2:
        emit('error', {'message': f'User {user2_name} not found'})
        return
    
    # Check if private room already exists between these users
    existing_room = None
    user1_private_rooms = [m.private_room_id for m in PrivateRoomMember.query.filter_by(user_id=user1.id).all()]
    user2_private_rooms = [m.private_room_id for m in PrivateRoomMember.query.filter_by(user_id=user2.id).all()]
    
    common_rooms = set(user1_private_rooms) & set(user2_private_rooms)
    
    if common_rooms:
        # Use the first common room
        room_id = list(common_rooms)[0]
        private_room = PrivateRoom.query.filter_by(id=room_id).first()
    else:
        # Create new private room
        private_room = PrivateRoom()
        db.session.add(private_room)
        db.session.commit()
        
        # Add both users to the private room
        member1 = PrivateRoomMember(user_id=user1.id, private_room_id=private_room.id)
        member2 = PrivateRoomMember(user_id=user2.id, private_room_id=private_room.id)
        db.session.add(member1)
        db.session.add(member2)
        db.session.commit()
    
    # Join the private room
    join_room(private_room.id)
    
    # Get private room history
    messages = PrivateMessage.query.filter_by(private_room_id=private_room.id).order_by(PrivateMessage.created_at.asc()).all()
    message_history = []
    for msg in messages:
        message_history.append({
            'username': msg.user.username,
            'message': msg.content,
            'timestamp': msg.created_at.strftime('%H:%M:%S'),
            'attachment': {
                'original_name': msg.attachment_original_name,
                'url': f'/static/uploads/{msg.attachment_path}' if msg.attachment_path else None
            } if msg.attachment_path else None
        })
    
    # Send private room history
    emit('private_room_history', {
        'messages': message_history,
        'room_id': private_room.id,
        'with_user': user2.username
    })
    
    # Notify the other user
    if user2.sid:
        emit('private_room_invite', {
            'room_id': private_room.id,
            'from_user': user1.username
        }, room=user2.sid)

@socketio.on('join_private_room')
def handle_join_private_room(data):
    room_id = data.get('room_id')
    user_id = data.get('user_id')
    
    # Get user
    user = User.query.filter_by(id=user_id).first()
    if not user:
        emit('error', {'message': 'User not found'})
        return
    
    # Check if private room exists
    private_room = PrivateRoom.query.filter_by(id=room_id).first()
    if not private_room:
        emit('error', {'message': 'Private room not found'})
        return
    
    # Check if user is part of this private room
    membership = PrivateRoomMember.query.filter_by(user_id=user.id, private_room_id=room_id).first()
    if not membership:
        emit('error', {'message': 'You are not part of this private room'})
        return
    
    join_room(room_id)
    
    # Get the other user's name
    other_member = PrivateRoomMember.query.filter(
        PrivateRoomMember.private_room_id == room_id,
        PrivateRoomMember.user_id != user.id
    ).first()
    other_user = User.query.filter_by(id=other_member.user_id).first()
    
    # Get private room history
    messages = PrivateMessage.query.filter_by(private_room_id=room_id).order_by(PrivateMessage.created_at.asc()).all()
    message_history = []
    for msg in messages:
        message_history.append({
            'username': msg.user.username,
            'message': msg.content,
            'timestamp': msg.created_at.strftime('%H:%M:%S'),
            'attachment': {
                'original_name': msg.attachment_original_name,
                'url': f'/static/uploads/{msg.attachment_path}' if msg.attachment_path else None
            } if msg.attachment_path else None
        })
    
    # Send private room history
    emit('private_room_history', {
        'messages': message_history,
        'room_id': room_id,
        'with_user': other_user.username
    })

@socketio.on('leave_private_room')
def handle_leave_private_room(data):
    user_id = data.get('user_id')
    
    # Get user
    user = User.query.filter_by(id=user_id).first()
    if not user:
        return
    
    # Find user's current private room membership
    membership = PrivateRoomMember.query.filter_by(user_id=user.id).first()
    if membership:
        leave_room(membership.private_room_id)
        emit('left_private_room', {'room_id': membership.private_room_id})

@socketio.on('client_message')
def handle_message(data):
    user_id = data.get('user_id')
    user = User.query.filter_by(id=user_id).first()
    if not user:
        return
    
    username = user.username
    message_content = data.get('message', '')
    is_private = data.get('is_private', False)
    attachment = data.get('attachment', None)
    
    message_data = {
        'username': username,
        'message': message_content,
        'timestamp': datetime.now().strftime('%H:%M:%S'),
        'attachment': attachment
    }
    
    if is_private:
        # Find user's current private room
        membership = PrivateRoomMember.query.filter_by(user_id=user.id).first()
        if membership:
            # Save to database
            private_message = PrivateMessage(
                user_id=user.id,
                private_room_id=membership.private_room_id,
                content=message_content,
                attachment_path=attachment['unique_name'] if attachment and 'unique_name' in attachment else None,
                attachment_original_name=attachment['filename'] if attachment and 'filename' in attachment else None
            )
            db.session.add(private_message)
            db.session.commit()
            
            # Add message ID to the data
            message_data['id'] = private_message.id
            
            emit('server_message', message_data, room=membership.private_room_id)
    else:
        # Find user's current public room
        membership = RoomMember.query.filter_by(user_id=user.id).first()
        if membership:
            room = Room.query.filter_by(id=membership.room_id).first()
            
            # Save to database
            message = Message(
                user_id=user.id,
                room_id=room.id,
                content=message_content,
                attachment_path=attachment['unique_name'] if attachment and 'unique_name' in attachment else None,
                attachment_original_name=attachment['filename'] if attachment and 'filename' in attachment else None
            )
            db.session.add(message)
            db.session.commit()
            
            # Add message ID to the data
            message_data['id'] = message.id
            
            emit('server_message', message_data, room=room.name)

@socketio.on('get_users')
def handle_get_users(data):
    room_name = data.get('room', 'general')
    room = Room.query.filter_by(name=room_name).first()
    
    if room:
        user_list = [m.user.username for m in RoomMember.query.filter_by(room_id=room.id).all()]
        emit('user_list', {'users': user_list, 'room': room_name})

@socketio.on('get_online_users')
def handle_get_online_users():
    online_users = User.query.filter_by(online=True).all()
    user_list = [{'id': user.id, 'username': user.username} for user in online_users]
    emit('online_users_list', {'users': user_list})

if __name__ == '__main__':                                        
    socketio.run(app, debug=True, host='0.0.0.0', port=5000)