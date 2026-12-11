"""Encena a ativação do provedor de memória local Holographic num tenant já em WhatsApp nativo.

Muda só ``home/config.yaml``: ``memory.provider: holographic`` e a seção
``plugins.hermes-memory-store``. Os dois arquivos env ficam byte a byte iguais.
Sem ``--stage`` apenas simula. Com ``--stage`` grava o mesmo formato de
encenamento que ``config_reload.py --staged`` aplica com o runtime parado, para
que o gateway antigo nunca leia um provedor que a imagem dele não tem.

Nunca imprime arquivos brutos: só a projeção fixa das chaves de memória.
"""

import argparse
import json
import sys

try:
    from .native_whatsapp_migrate import (
        MigrationError, parse_yaml, read_config, read_policy_env, require_root, stage_files)
    from .tenant_profile import load_profile
    from .verify_native_whatsapp import CONFIG_FILES
except ImportError:
    from native_whatsapp_migrate import (
        MigrationError, parse_yaml, read_config, read_policy_env, require_root, stage_files)
    from tenant_profile import load_profile
    from verify_native_whatsapp import CONFIG_FILES

PROVIDER = 'holographic'
SECTION = 'hermes-memory-store'
# scope user: um banco por pessoa; o que Iago e Diego dizem nos testes não vira fato do Gustavo.
# recall_indicator false: sem a mensagem extra "recalled N memories" antes de cada resposta no WhatsApp.
# auto_extract false: a extração automática só entende inglês, russo e chinês.
# mirror_memory_writes true: cada gravação da memória nativa também vira fato pesquisável.
SETTINGS = {
    'scope': 'user',
    'mirror_memory_writes': True,
    'auto_extract': False,
    'recall_indicator': False,
    'recall_source': 'off',
}


def prepare(original):
    runtime, home, yaml_config = (original[name].decode('utf-8') for name in CONFIG_FILES)
    if read_policy_env(runtime).get('DOERS_WHATSAPP_ACCESS_MANAGED') != '0':
        raise MigrationError('tenant_nao_esta_em_whatsapp_nativo')
    config = parse_yaml(yaml_config)
    if not isinstance(config, dict):
        raise MigrationError('config_yaml_invalido')
    memory = config.get('memory')
    if memory is None:
        # Sem a seção, o Hermes usa os padrões; criamos só a chave do provedor.
        memory = config['memory'] = {}
    if not isinstance(memory, dict):
        raise MigrationError('secao_memory_invalida')
    current = memory.get('provider') or ''
    if current not in ('', PROVIDER):
        raise MigrationError('outro_provedor_de_memoria_configurado')
    plugins = config.get('plugins')
    if plugins is None:
        plugins = config['plugins'] = {}
    if not isinstance(plugins, dict):
        raise MigrationError('secao_plugins_invalida')
    disabled = plugins.get('disabled') or []
    if PROVIDER in disabled:
        raise MigrationError('holographic_desativado_em_plugins')
    existing = plugins.get(SECTION)
    if existing is not None and not isinstance(existing, dict):
        raise MigrationError('secao_hermes_memory_store_invalida')
    merged = dict(existing or {})
    merged.update(SETTINGS)
    if current == PROVIDER and existing == merged:
        raise MigrationError('nada_a_mudar')
    memory['provider'] = PROVIDER
    plugins[SECTION] = merged

    import yaml
    rendered = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
    reparsed = parse_yaml(rendered)
    if reparsed != config:
        raise MigrationError('yaml_gerado_divergente')
    before = parse_yaml(yaml_config)
    for key in set(before) | set(reparsed):
        if key not in ('memory', 'plugins') and before.get(key) != reparsed.get(key):
            raise MigrationError('mudanca_fora_da_memoria')
    before_memory = before.get('memory') or {}
    for key in set(before_memory) | set(reparsed['memory']):
        if key != 'provider' and before_memory.get(key) != reparsed['memory'].get(key):
            raise MigrationError('mudanca_fora_da_memoria')
    before_plugins = before.get('plugins') or {}
    for key in set(before_plugins) | set(reparsed['plugins']):
        if key != SECTION and before_plugins.get(key) != reparsed['plugins'].get(key):
            raise MigrationError('mudanca_fora_da_memoria')
    return {
        CONFIG_FILES[0]: original[CONFIG_FILES[0]],
        CONFIG_FILES[1]: original[CONFIG_FILES[1]],
        CONFIG_FILES[2]: rendered.encode('utf-8'),
    }


def view(raw):
    config = parse_yaml(raw.decode('utf-8'))
    plugins = config.get('plugins') or {}
    return {'memory.provider': (config.get('memory') or {}).get('provider') or '',
            'plugins.' + SECTION: plugins.get(SECTION)}


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, 'Encenamento recusado: argumentos inválidos.\n')


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--stage', action='store_true', help='Grava somente os arquivos encenados.')
    args = parser.parse_args(argv)
    try:
        profile = load_profile(args.tenant)
    except ValueError:
        parser.exit(2, 'Encenamento recusado: tenant desconhecido ou catálogo inválido.\n')
    try:
        if args.stage:
            require_root()
        original = read_config(profile.root)
        prepared = prepare(original)
        plan = {'tenant': profile.slug,
                'antes': view(original[CONFIG_FILES[2]]),
                'depois': view(prepared[CONFIG_FILES[2]]),
                'env_inalterados': all(original[name] == prepared[name] for name in CONFIG_FILES[:2])}
        print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
        if args.stage:
            folder = stage_files(profile.root, profile.slug, original, prepared)
            print(f'Arquivos encenados em {folder}')
        else:
            print('Simulação concluída. Arquivos gravados: 0.')
    except MigrationError as exc:
        parser.exit(1, f'Encenamento recusado: {exc}.\n')
    except Exception as exc:
        # Erros de parser e de arquivo podem conter conteúdo privado.
        parser.exit(1, f'Encenamento recusado: configuração ou estado inválido ({type(exc).__name__}).\n')


if __name__ == '__main__':
    main()
