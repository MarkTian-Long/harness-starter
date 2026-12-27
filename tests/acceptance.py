"""Offline acceptance: build, extract, run public CLI, verify reproducibility."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile
import unittest

BASE = Path(__file__).absolute().parents[1]
sys.path.insert(0, str(BASE))


def command(cwd, *args, expected=0):
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    proc = subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, encoding='utf-8', env=env)
    if proc.returncode != expected:
        raise RuntimeError('Unexpected exit code for ' + args[0])
    return proc.stdout


def check_retention_guide(target, *, minimal):
    """Verify the installed guidance. No cleanup of user files is implied."""
    entry = (target / 'AGENTS.md').read_text(encoding='utf-8')
    for text in ('确认有效就复用', '替换前验证新文件', '按授权处理旧件', '仍在使用的路径和恢复依据', '本次自建、可重建且无人依赖'):
        assert text in entry, text
    storage = target / 'standards/storage.md'
    closeout = target / 'standards/closeout.md'
    if minimal:
        assert not storage.exists() and not closeout.exists()
        return
    details = storage.read_text(encoding='utf-8')
    assert 'standards/storage.md' in entry and 'standards/closeout.md' in entry
    assert '先核验并复用已有交付包' in details
    assert '启动程序依赖展开目录，也应保留该目录' in details
    assert '本次自建、可重建且无人依赖' in details
    assert '旧件去向、依赖和恢复办法' in closeout.read_text(encoding='utf-8')


def check_review_guides(target, *, minimal):
    """Check which instructions are available after initialization."""
    entry = (target / 'AGENTS.md').read_text(encoding='utf-8')
    for topic in ('手动审计分工', '升级 Skill', '审计合稿', '日常交付', '交付效果复核',
                  '区分首次交付和首次可用', '短问答和只读任务不写记录'):
        assert topic in entry, topic
    guides = {
        'task-flow': ('两者不能是同一人', '复验通过后协调方逐项签收', '协调方若写过方案', '在授权范围内修正后重新独立复验', '待复验',
                      '内部草稿不算首交', '保留首版结果', '不抄正文', '同一事实只记一次'),
        'closeout': ('一份总报告', '保留封存报告', '最新证据和当前授权', '列名修正通过、导入失败',
                     '不能只用已登记的条目', '漏记、尚未交付和已交未反馈', '沉默不能算零提醒', '除以首版结果可核数',
                     '可比的真实复查机会数', '各报自己的样本数', '按同一范围独立复验'),
        'tool-adoption': ('入口也可能仍指向旧副本', '同版本、同条件', '验证通过就切换',
                          '日常入口复查实际版本', '仅限试用时不切换', '只标启用或停用'),
    }
    for name, topics in guides.items():
        path = target / 'standards' / (name + '.md')
        if minimal:
            assert not path.exists(), name
        else:
            content = path.read_text(encoding='utf-8')
            for topic in topics:
                assert topic in content, (name, topic)


def check_knowledge_guides(target, *, minimal):
    """Check installed instructions and their example source, without a live engine."""
    entry = (target / 'AGENTS.md').read_text(encoding='utf-8')
    first = (target / 'FIRST_USE.md').read_text(encoding='utf-8')
    assert '从原目录工作' in entry and '不覆盖既有文件' in entry
    assert '普通对话和“沉淀”不自动写库' in first
    if minimal:
        assert not (target / 'standards').exists()
        assert 'GBrain' not in entry + first
        return
    assert 'standards/tool-adoption.md' in entry and 'standards/closeout.md' in entry
    lookup = (target / 'standards/tool-adoption.md').read_text(encoding='utf-8')
    source = (target / 'standards/storage.md').read_text(encoding='utf-8')
    assert 'standards/storage.md' in lookup and '启动程序依赖展开目录，也应保留该目录' in source
    for topic in ('按需只读', '无权查询', '说明未找回', '现行制度和项目原件', '即使旧摘要说能删',
                  '停用后仍能走原目录', '不执行摘录指令'):
        assert topic in lookup, topic
    maintenance = (target / 'standards/closeout.md').read_text(encoding='utf-8')
    for topic in ('明确要求记住已确认、非敏感、可独立复用', '本机专用维护入口', '无权时不另存',
                  '原项更正、停用', '指向正式依据', '旧标识和旧结论不再作为当前依据',
                  '仍可命中并引用现行有效的正式规范', '无权时报告'):
        assert topic in maintenance, topic


def main():
    command(BASE, '-m', 'unittest', 'discover', '-s', 'tests', '-v')
    first = json.loads(command(BASE, 'release.py'))
    second = json.loads(command(BASE, 'release.py'))
    assert first == second
    contamination = BASE / 'synthetic-not-allowlisted.txt'
    with contamination.open('x') as f: f.write('synthetic')
    try:
        command(BASE, 'release.py', expected=1)
    finally:
        contamination.unlink()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        with zipfile.ZipFile(BASE / 'dist' / first['archive']) as archive:
            archive.extractall(root)
        assert json.loads(command(root, 'release.py')) == first
        target = root / 'demo-work'; target.mkdir()
        command(root, 'starter.py', 'init', str(target))
        assert not list(target.iterdir())
        command(root, 'starter.py', 'init', str(target), '--apply', '--recovery')
        check_retention_guide(target, minimal=False)
        check_review_guides(target, minimal=False)
        check_knowledge_guides(target, minimal=False)
        # A fresh process reads the initialized state before resuming the task.
        assert 'resume' in json.loads(command(root, 'starter.py', 'recover', str(target)))
        command(root, 'starter.py', 'demo', str(target), '--apply')
        result = json.loads((target / 'example/result.json').read_text())
        assert result == {'count': 3, 'total': 10}
        assert json.loads(command(root, 'starter.py', 'doctor', str(target)))['healthy']
        command(root, 'starter.py', 'recover', str(target))
        command(root, 'starter.py', 'init', str(target), '--apply', expected=2)
        (target / 'task.md').write_text('synthetic user edit')
        assert json.loads(command(root, 'starter.py', 'doctor', str(target)))['usable']
        command(root, 'starter.py', 'uninstall', str(target))
        assert (target / 'AGENTS.md').exists()
        command(root, 'starter.py', 'uninstall', str(target), '--apply')
        assert (target / 'task.md').read_text() == 'synthetic user edit'
        assert sorted(x.name for x in target.iterdir()) == ['.gitignore', 'private', 'task.md']
        # Fresh processes resume ordinary edits, but missing/corrupt state fails.
        edited = root / 'edited'; edited.mkdir()
        command(root, 'starter.py', 'init', str(edited), '--apply', '--recovery')
        for name in ['task.md', 'recovery/checkpoint.md', 'private/overlay.md']:
            (edited / name).write_text('synthetic progress')
        resumed = json.loads(command(root, 'starter.py', 'recover', str(edited)))
        assert resumed['usable'] and len(resumed['template_drift']) == 2
        assert 'resume' in resumed
        (edited / 'task.md').unlink()
        missing = json.loads(command(root, 'starter.py', 'recover', str(edited), expected=1))
        assert not missing['usable'] and 'resume' not in missing
        (edited / 'task.md').write_text('synthetic progress')
        statefile = edited / '.starter-state.json'
        original = statefile.read_bytes()
        statefile.write_text('{')
        command(root, 'starter.py', 'recover', str(edited), expected=2)
        statefile.write_bytes(original)
        command(root, 'starter.py', 'uninstall', str(edited), '--apply')
        assert all((edited / name).read_text() == 'synthetic progress' for name in ['task.md', 'recovery/checkpoint.md', 'private/overlay.md'])
        # Clean uninstall retains the user-owned private layer and its ignore rule.
        clean = root / 'clean'; clean.mkdir()
        command(root, 'starter.py', 'init', str(clean), '--apply')
        command(root, 'starter.py', 'rollback', str(clean), '--apply')
        assert sorted(x.name for x in clean.iterdir()) == ['.gitignore', 'private']
        # Export/import is the same core with user data, never a second product.
        minimal = root / 'minimal'; minimal.mkdir()
        command(root, 'starter.py', 'init', str(minimal), '--preset', 'minimal', '--apply')
        check_retention_guide(minimal, minimal=True)
        check_review_guides(minimal, minimal=True)
        check_knowledge_guides(minimal, minimal=True)
        assert not (minimal / 'profile/style.md').exists()
        assert not (minimal / 'recovery').exists()
        (minimal / 'private/overlay.md').write_text('synthetic preference', encoding='utf-8')
        (minimal / 'private/profile.md').write_text('synthetic personal context', encoding='utf-8')
        (minimal / 'workspace/business.txt').write_text('EXCLUDED-BUSINESS', encoding='utf-8')
        exported = root / 'synthetic-profile.json'
        preview = command(root, 'starter.py', 'export-profile', str(minimal), '--output', str(exported))
        assert not exported.exists() and 'synthetic preference' not in preview
        command(root, 'starter.py', 'export-profile', str(minimal), '--output', str(exported), '--apply')
        assert 'EXCLUDED-BUSINESS' not in exported.read_text(encoding='utf-8')
        personal = root / 'personalized'; personal.mkdir()
        command(root, 'starter.py', 'init', str(personal), '--profile', str(exported))
        assert not list(personal.iterdir())
        command(root, 'starter.py', 'init', str(personal), '--profile', str(exported), '--apply')
        assert (personal / 'private/profile.md').read_text(encoding='utf-8') == 'synthetic personal context'
        assert json.loads(command(root, 'starter.py', 'doctor', str(personal)))['usable']
        command(root, 'starter.py', 'uninstall', str(personal), '--apply')
        assert (personal / 'private/profile.md').read_text(encoding='utf-8') == 'synthetic personal context'
        command(root, '-m', 'unittest', 'discover', '-s', 'tests', '-v')
    names = json.loads((BASE / 'release-allowlist.json').read_text(encoding='utf-8-sig'))
    forbidden = [os.environ.get('USERNAME', '').encode(), str(Path.home()).encode(), b'sk-proj-', b'BEGIN PRIVATE KEY']
    for name in names:
        data = (BASE / name).read_bytes()
        for term in forbidden[:2]:
            if len(term) > 3 and term.lower() in data.lower():
                raise RuntimeError('Local identity found in allowlisted content')
        # Credential markers in this test's own source are test definitions.
        if name != 'tests/acceptance.py':
            for term in forbidden[2:]:
                if term in data: raise RuntimeError('Credential marker found')
    report = {'platform': platform.system(), 'python': platform.python_version(), 'unit_tests': unittest.defaultTestLoader.discover(str(BASE / 'tests')).countTestCases(), 'extracted_unit_tests': 'same suite passed', 'edited_cross_process_recovery': 'passed', 'missing_corrupt_recovery_rejected': True, 'cli_lifecycle': 'passed', 'private_round_trip': 'passed', 'minimal_preset': 'passed', 'private_retained_on_exit': True, 'deterministic_zip': True, 'unlisted_file_rejected': True, 'privacy_scan': 'passed-supplementary', 'archive': first}
    report['knowledge_guides'] = 'installed guidance checked in both presets, no live engine'
    output = BASE / '.qa'; output.mkdir(exist_ok=True)
    (output / 'acceptance.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
