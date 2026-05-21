import uuid
import json
from datetime import datetime
import numpy as np
from PIL import Image
import joblib
from django.shortcuts import render, redirect
from django.core.files.storage import FileSystemStorage
from django.conf import settings
from django.http import JsonResponse

model_path = settings.BASE_DIR / 'svm_prediction_images.joblib'
clf = joblib.load(model_path)

THRESHOLD_SURE = 0.65

def predict_image(image_path):
    img = Image.open(image_path).convert("L")
    img_resized = img.resize((128, 128))
    img_array = np.array(img_resized).reshape(1, -1)
    proba = clf.predict_proba(img_array)[0]
    pred = clf.predict(img_array)[0]
    confidence = float(proba[pred])
    label = "Voiture" if pred == 1 else "Meuble"
    is_sure = confidence >= THRESHOLD_SURE
    return label, confidence, is_sure

def get_sessions(request):
    if 'sessions_data' not in request.session:
        request.session['sessions_data'] = {}
    if 'current_session_id' not in request.session:
        sid = str(uuid.uuid4())
        now = datetime.now().strftime("%d/%m %H:%M")
        request.session['sessions_data'][sid] = {
            'name': f'Session du {now}',
            'created': datetime.now().isoformat(),
            'history': [],
            'stats': {'correct': 0, 'incorrect': 0, 'unsure': 0},
        }
        request.session['current_session_id'] = sid
        request.session.modified = True
    return request.session['sessions_data'], request.session['current_session_id']

def switch_session(request, sid):
    sessions = request.session.get('sessions_data', {})
    if sid in sessions:
        request.session['current_session_id'] = sid
        request.session.modified = True

def new_session(request):
    sessions = request.session.get('sessions_data', {})
    sid = str(uuid.uuid4())
    now = datetime.now().strftime("%d/%m %H:%M")
    sessions[sid] = {
        'name': f'Session du {now}',
        'created': datetime.now().isoformat(),
        'history': [],
        'stats': {'correct': 0, 'incorrect': 0, 'unsure': 0},
    }
    request.session['sessions_data'] = sessions
    request.session['current_session_id'] = sid
    request.session.modified = True
    return sid

def rename_session(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            sid = data.get('sid')
            name = data.get('name', '').strip()
        except (json.JSONDecodeError, TypeError):
            return JsonResponse({'error': 'invalid'}, status=400)
        sessions = request.session.get('sessions_data', {})
        if sid in sessions and name:
            sessions[sid]['name'] = name[:50]
            request.session['sessions_data'] = sessions
            request.session.modified = True
            return JsonResponse({'ok': True})
        return JsonResponse({'error': 'not found'}, status=404)
    return JsonResponse({'error': 'method'}, status=405)

def delete_session(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            sid = data.get('sid')
        except (json.JSONDecodeError, TypeError):
            return JsonResponse({'error': 'invalid'}, status=400)
        sessions = request.session.get('sessions_data', {})
        if sid in sessions and len(sessions) > 1:
            del sessions[sid]
            request.session['sessions_data'] = sessions
            if request.session.get('current_session_id') == sid:
                request.session['current_session_id'] = list(sessions.keys())[-1]
            request.session.modified = True
            return JsonResponse({'ok': True, 'current': request.session['current_session_id']})
        return JsonResponse({'error': 'cannot delete last'}, status=400)
    return JsonResponse({'error': 'method'}, status=405)

def index(request):
    if request.method == 'GET':
        if request.GET.get('new_session'):
            new_session(request)
            return redirect('/')
        switch_to = request.GET.get('switch_to')
        if switch_to:
            switch_session(request, switch_to)

    sessions, current_id = get_sessions(request)
    current = sessions.get(current_id)

    if request.method == 'POST' and request.FILES.get('image'):
        uploaded_file = request.FILES['image']
        fs = FileSystemStorage(location=settings.MEDIA_ROOT / 'uploads')
        filename = fs.save(uploaded_file.name, uploaded_file)
        image_url = fs.url('uploads/' + filename)
        file_path = settings.MEDIA_ROOT / 'uploads' / filename
        label, conf, sure = predict_image(file_path)
        prediction_id = str(uuid.uuid4())

        entry = {
            'id': prediction_id,
            'image_url': image_url,
            'label': label,
            'confidence': round(conf * 100, 1),
            'is_sure': sure,
            'feedback': None,
        }
        current['history'].append(entry)
        if not sure:
            current['stats']['unsure'] += 1
        sessions[current_id] = current
        request.session['sessions_data'] = sessions
        request.session.modified = True

        return redirect('/')

    session_list = [
        {'id': sid, 'name': s['name'], 'count': len(s['history']),
         'current': sid == current_id}
        for sid, s in sessions.items()
    ]

    context = {
        'history': current['history'],
        'stats': current['stats'],
        'threshold': int(THRESHOLD_SURE * 100),
        'current_session_id': current_id,
        'current_session_name': current['name'],
        'sessions': session_list,
    }
    return render(request, 'classifier/index.html', context)

def get_context(request):
    sessions, current_id = get_sessions(request)
    current = sessions.get(current_id, {})
    session_list = [
        {'id': sid, 'name': s['name'], 'count': len(s['history']),
         'current': sid == current_id}
        for sid, s in sessions.items()
    ]
    return {
        'history': current.get('history', []),
        'stats': current.get('stats', {'correct': 0, 'incorrect': 0, 'unsure': 0}),
        'threshold': int(THRESHOLD_SURE * 100),
        'current_session_id': current_id,
        'current_session_name': current.get('name', ''),
        'sessions': session_list,
    }

def feedback(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            pred_id = data.get('id')
            is_correct = data.get('correct')
        except (json.JSONDecodeError, TypeError):
            return JsonResponse({'error': 'invalid'}, status=400)

        sessions = request.session.get('sessions_data', {})
        current_id = request.session.get('current_session_id')
        current = sessions.get(current_id, {})
        history = current.get('history', [])
        stats = current.get('stats', {'correct': 0, 'incorrect': 0, 'unsure': 0})

        for entry in history:
            if entry['id'] == pred_id:
                if entry['feedback'] is not None:
                    return JsonResponse({'error': 'already'}, status=400)
                entry['feedback'] = is_correct
                if is_correct:
                    stats['correct'] += 1
                    if not entry['is_sure']:
                        stats['unsure'] = max(0, stats['unsure'] - 1)
                else:
                    stats['incorrect'] += 1
                break

        current['history'] = history
        current['stats'] = stats
        sessions[current_id] = current
        request.session['sessions_data'] = sessions
        request.session.modified = True
        return JsonResponse({'ok': True, 'stats': stats})
    return JsonResponse({'error': 'method'}, status=405)
