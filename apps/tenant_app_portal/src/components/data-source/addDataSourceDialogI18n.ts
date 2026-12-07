import i18n from '@/i18n/config'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    components: {
      addDataSourceDialog: {
        title: 'Add Data Source',
        editTitle: 'Edit Data Source',
        createDescription: 'Connect a new data source for querying',
        editDescription: 'Edit data source {{name}}',
        typeChangeDisabled: 'Data source type cannot be changed after creation',
        basicInfo: 'Basic Information',
        name: 'Name',
        namePlaceholder: 'My Data Source',
        description: 'Description',
        descPlaceholder: 'Optional description',
        connectionConfig: 'Connection',
        connectionConfigSharedHint:
          'Everyone uses this login to query data and refresh table lists.',
        connectionConfigUserTitle: 'Server',
        connectionConfigUserHint:
          'Where the database lives. Each person adds their own username and password on the Data Assets page.',
        updateSuccess: 'Data source {{name}} updated successfully',
        createSuccess: 'Data source created successfully',
        saveFailed: 'Failed to save data source',
        cancelConfirmTitle: 'Discard changes?',
        cancelConfirmDesc: 'You have unsaved changes. Are you sure you want to discard them?',
        continueEditing: 'Continue Editing',
        discard: 'Discard',
        credentialMode: 'Credential mode',
        credentialModeSharedTitle: 'Shared',
        credentialModeSharedSubtitle: 'One connection for the whole tenant',
        credentialModeUserTitle: 'Per-user',
        credentialModeUserSubtitle: 'Each member saves their own login',
        credentialModeHelpShared: 'Fill in one connection below.',
        credentialModeHelpUser:
          'Set the server, then a sync login. Members connect with their own login on Data Assets.',
        metadataSyncTitle: 'Catalog sync login',
        metadataSyncHelp:
          'Platform account used to discover tables and refresh schemas. Not used when members run queries.',
        metadataSyncUsername: 'Sync username',
        metadataSyncPassword: 'Sync password',
        metadataSyncToken: 'Sync access token',
      },
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    components: {
      addDataSourceDialog: {
        title: '添加数据源',
        editTitle: '编辑数据源',
        createDescription: '连接新的数据源进行查询',
        editDescription: '编辑数据源 {{name}}',
        typeChangeDisabled: '数据源类型创建后不可更改',
        basicInfo: '基本信息',
        name: '名称',
        namePlaceholder: '我的数据源',
        description: '描述',
        descPlaceholder: '可选描述',
        connectionConfig: '连接',
        connectionConfigSharedHint: '所有人用下方账号查询并刷新表列表。',
        connectionConfigUserTitle: '服务器',
        connectionConfigUserHint: '数据库地址；成员在数据资产页各自填写账号密码。',
        updateSuccess: '数据源 {{name}} 更新成功',
        createSuccess: '数据源创建成功',
        saveFailed: '保存数据源失败',
        cancelConfirmTitle: '放弃更改？',
        cancelConfirmDesc: '你有未保存的更改，确定要放弃吗？',
        continueEditing: '继续编辑',
        discard: '放弃',
        credentialMode: '凭证模式',
        credentialModeSharedTitle: '共享',
        credentialModeSharedSubtitle: '租户统一连接',
        credentialModeUserTitle: '用户',
        credentialModeUserSubtitle: '每人各自登录',
        credentialModeHelpShared: '在下方填写一套连接信息。',
        credentialModeHelpUser: '先填服务器，再填同步账号；成员在数据资产页使用自己的登录。',
        metadataSyncTitle: '目录同步账号',
        metadataSyncHelp: '平台用于发现表与刷新表结构；不用于成员日常查询。',
        metadataSyncUsername: '同步用户名',
        metadataSyncPassword: '同步密码',
        metadataSyncToken: '同步访问令牌',
      },
    },
  },
  true,
  true
)
