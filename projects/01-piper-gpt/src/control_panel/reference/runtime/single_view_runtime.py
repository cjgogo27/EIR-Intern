"""Future collector observer contract. Applied BEFORE teacher input/checkpoints, never to archived data."""
import re

def normalize_observation(message):
    if message.get('role') != 'user' or not isinstance(message.get('content'), list):
        return message
    images = [p for p in message['content'] if p.get('type') == 'image_url']
    if not images:
        return message
    text = '\n'.join(p['text'] for p in message['content'] if p.get('type') == 'text')
    text = re.sub(r'Two real scan views; last matches current arm pose\.',
                  'Current scan view; it matches the reported arm pose.', text)
    text = re.sub(r'Two sequential real observation views: image 1 earlier arm pose, image 2 current arm pose\. Objects were not intentionally moved\.',
                  'Current scan view; it matches the reported arm pose. Earlier views were used internally for perception.', text)
    return {**message, 'content': [images[-1], {'type': 'text', 'text': text}]}

def install():
    from guava.collection import rollout
    append = rollout.append_observation
    configure = rollout.configure_context
    def one_view(messages, text, image, gripper):
        before = len(messages)
        result = append(messages, text, image, gripper)
        for i in range(before, len(messages)):
            messages[i] = normalize_observation(messages[i])
        return result
    def configured(*args, **kwargs):
        values = list(configure(*args, **kwargs))
        prompt = values[2]
        prompt = prompt.replace('After home_pose, two REAL images from the same fixed external camera are supplied, with the robot moved to different observation poses. Compare BOTH for occluded objects; they are observations of one scene, not separate scenes. The last image matches the reported current gripper state.',
                                'home_pose scans from different arm poses internally. Only ONE current external-camera image is supplied per turn; this image matches the reported current gripper state.')
        prompt = prompt.replace('both observation views', 'the current observation').replace('both current image positions', 'both objects in the current image')
        prompt = prompt.replace('Two REAL scan images from home_pose show the same fixed camera at different arm poses; compare both for occlusion, last is current.',
                                'home_pose scans internally but supplies ONE current camera image. If an object is hidden, treat its state as unconfirmed.')
        values[2] = prompt
        values[5]['observation_contract'] = 'one-current-image-per-turn-before-teacher-and-checkpoint-v1'
        return tuple(values)
    rollout.append_observation = one_view
    rollout.configure_context = configured
